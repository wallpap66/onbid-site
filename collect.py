"""온비드 부동산 공매 물건을 받아 site/data/items.json 으로 저장합니다.
인증키는 환경변수 ONBID_API_KEY 에서만 읽습니다. 이 파일에 키를 적지 마세요."""
import http.client, json, os, sys, time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

URL = os.environ.get("ONBID_URL",
    "https://apis.data.go.kr/B010003/OnbidRlstListSrvc2/getRlstCltrList2")
OUT = Path(__file__).parent / "site" / "data" / "items.json"
KST = timezone(timedelta(hours=9))

# ---- 바꿔도 되는 설정 ----
PROPERTY_TYPES = {"0007": "압류재산", "0005": "기타일반재산", "0002": "공유재산",
                  "0010": "국유재산", "0008": "수탁재산"}
DISPOSAL = "0001"   # 0001 = 매각
ROWS = 500          # 한 번에 받을 건수 (크면 온비드 서버가 시간 초과를 냄)
MAX_PAGES = 60      # 종류별 최대 페이지 (호출량 보호)
RETRIES = 25        # 수집 도중 끊겼을 때 시도 횟수
FIRST_RETRIES = 7   # 처음부터 접속이 안 될 때 시도 횟수 (넘으면 다른 서버에서 시도)
# --------------------------


class ApiError(Exception):
    pass


def parse(raw):
    """응답에서 (물건 목록, 전체 건수)를 꺼냅니다. 오류 응답이면 ApiError."""
    try:
        data = json.loads(raw)
    except ValueError:
        raise ApiError("JSON이 아닌 응답: " + raw[:200].decode("utf-8", "replace"))
    gate = data.get("OpenAPI_ServiceResponse")
    if gate:
        h = gate.get("cmmMsgHeader", {})
        raise ApiError(f"{h.get('returnReasonCode')} {h.get('returnAuthMsg') or h.get('errMsg')}")
    data = data.get("response", data)
    head = data.get("header") or data.get("result") or {}
    code = str(head.get("resultCode", ""))
    if code == "03":                       # 해당 종류의 물건이 없음
        return [], 0
    if code != "00":
        raise ApiError(f"{code} {head.get('resultMsg', '알 수 없는 응답')}")
    body = data.get("body") or {}
    items = body.get("items") or []
    if isinstance(items, dict):
        items = items.get("item") or []
    if isinstance(items, dict):
        items = [items]
    return items, int(body.get("totalCount") or len(items))


_conn = None
_reached = False   # 한 번이라도 응답을 받았는지


def fetch(path):
    """연결 하나를 계속 재사용합니다. 접속은 10초, 응답은 120초까지 기다립니다."""
    global _conn, _reached
    try:
        if _conn is None:
            u = urllib.parse.urlsplit(URL)
            kind = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
            _conn = kind(u.netloc, timeout=10)
            _conn.connect()
            _conn.sock.settimeout(120)
        _conn.request("GET", path)
        r = _conn.getresponse()
        raw = r.read()
        _reached = _reached or r.status == 200
        if r.will_close:
            _conn.close()
            _conn = None
        return r.status, raw
    except (OSError, http.client.HTTPException):
        if _conn:
            _conn.close()
        _conn = None
        raise


def call(key, **params):
    query = urllib.parse.urlencode({"serviceKey": key, "resultType": "json", **params})
    path = f"{urllib.parse.urlsplit(URL).path}?{query}"
    last = None
    for attempt in range(RETRIES):
        if attempt >= FIRST_RETRIES and not _reached:
            break
        if attempt:
            print(f"  재시도 {attempt}: {last}", flush=True)
            time.sleep(min(2 * attempt, 20))
        try:
            status, raw = fetch(path)
        except (OSError, http.client.HTTPException) as e:
            last = f"연결 실패 ({type(e).__name__})"
            continue
        if status == 200:
            return parse(raw)
        if status < 500 and status != 429:
            try:
                parse(raw)
            except ApiError as detail:
                raise ApiError(f"HTTP {status}: {detail}")
            raise ApiError(f"HTTP {status}")
        last = f"HTTP {status}"
    raise ApiError(last)


def number(v):
    """'비공개'처럼 숫자가 아닌 값은 None."""
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


def won(v):
    n = number(v)
    return int(n) if n and n > 0 else None


def when(v):
    """yyyyMMddHHmm. 2999년은 '일정 미정' 표시라 None."""
    v = str(v or "")
    return v[:12] if len(v) >= 12 and v.isdigit() and v[:4] < "2900" else None


def tidy(x):
    price, appraisal = won(x.get("lowstBidPrcIndctCont")), won(x.get("apslEvlAmt"))
    return {
        "id": x.get("cltrMngNo"),
        "name": x.get("onbidCltrNm") or "(이름 없음)",
        "type": x.get("prptDivNm") or PROPERTY_TYPES.get(x.get("prptDivCd"), ""),
        "use": x.get("cltrUsgMclsCtgrNm") or "기타",
        "use2": x.get("cltrUsgSclsCtgrNm") or "",
        "sido": x.get("lctnSdnm") or "기타",
        "sgg": x.get("lctnSggnm") or "",
        "emd": x.get("lctnEmdNm") or "",
        "price": price,
        "appraisal": appraisal,
        "fails": int(number(x.get("usbdNft")) or 0),
        "start": when(x.get("cltrBidBgngDt")),
        "end": when(x.get("cltrBidEndDt")),
        "land": number(x.get("landSqms")) or None,
        "bld": number(x.get("bldSqms")) or None,
        "share": x.get("alcYn") == "Y",        # 지분 물건
        "direct": x.get("pvctTrgtYn") == "Y",  # 수의계약 가능
        "status": x.get("pbctStatNm") or "",
    }


def nearest_rounds(items, now):
    """같은 물건이 회차별로 여러 번 오므로, 아직 안 끝난 가장 가까운 회차만 남깁니다."""
    best = {}
    for it in items:
        if not it["id"] or "취소" in it["status"] or (it["end"] and it["end"] < now):
            continue
        old = best.get(it["id"])
        if old is None or (it["end"] or "9") < (old["end"] or "9"):
            best[it["id"]] = it
    return sorted(best.values(), key=lambda i: (i["end"] or "9", i["id"]))


def main():
    key = urllib.parse.unquote(os.environ.get("ONBID_API_KEY", "").strip())
    if not key:
        sys.exit("ONBID_API_KEY 가 없습니다. GitHub Secrets 등록을 확인하세요.")
    rows, calls, began = [], 0, time.time()
    for code, label in PROPERTY_TYPES.items():
        for direct in ("N", "Y"):
            got = 0
            for page in range(1, MAX_PAGES + 1):
                try:
                    items, total = call(key, pageNo=page, numOfRows=ROWS, prptDivCd=code,
                                        dspsMthodCd=DISPOSAL, pvctTrgtYn=direct)
                except ApiError as e:
                    sys.exit(f"수집 실패 [{label}]: {e}\n기존 홈페이지는 그대로 유지됩니다.")
                calls += 1
                rows += items
                got += len(items)
                if not items or got >= total:
                    break
                time.sleep(0.2)
            else:
                print(f"주의: {label} 물건이 많아 {got}건까지만 받았습니다.")
            print(f"{label} (수의계약 {direct}): {got}건, 누적 {time.time() - began:.0f}초", flush=True)
    now = datetime.now(KST)
    items = nearest_rounds([tidy(r) for r in rows], now.strftime("%Y%m%d%H%M"))
    if not items:
        sys.exit("받은 물건이 0건이라 저장하지 않았습니다.")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"updated": now.isoformat(timespec="minutes"), "sample": False,
                   "items": items}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"완료: 물건 {len(items)}개 저장, API {calls}회 호출")


if __name__ == "__main__":
    main()
