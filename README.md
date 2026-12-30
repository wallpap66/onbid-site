# 공매 물건 찾기

온비드 부동산 공매(매각) 물건을 하루 두 번 받아 홈페이지로 보여 줍니다.

| 파일 | 역할 |
|---|---|
| `collect.py` | 온비드 API에서 물건을 받아 저장 |
| `site/index.html` | 홈페이지 화면 |
| `site/data/items.json` | 물건 데이터 (처음에는 가짜 예시) |
| `.github/` | 자동 실행과 게시 |

## 설치
1. GitHub에 **Public** 저장소를 만들고 `collect.py`, `README.md`, `site` 폴더를 올립니다.
2. **Settings → Pages → Source**를 **GitHub Actions**로 바꿉니다.
3. **Settings → Secrets and variables → Actions → New repository secret**에서 이름 `ONBID_API_KEY`, 값에 인증키를 넣습니다.
4. **Add file → Create new file**에서 파일 이름을 `.github/workflows/update.yml`로 적고, 같은 이름의 파일 내용을 붙여넣어 저장합니다. 저장하면 첫 실행이 시작됩니다.
5. **Actions** 탭에서 초록색 체크가 뜨면 실행 결과에 홈페이지 주소가 나옵니다.

인증키는 Secrets에만 넣으세요. 코드, 이슈, 화면 캡처에 남기면 안 됩니다.

## 문제가 생기면
Actions에서 실패한 실행을 열고 "온비드 물건 수집" 단계를 봅니다.

- **30 / 등록되지 않은 키:** 키를 다시 복사하고 활용신청 승인을 확인합니다. 승인 직후라면 잠시 뒤 다시 실행합니다.
- **22 / 호출량 초과:** 다음 날 다시 실행합니다.
- **연결 실패:** GitHub 서버에 따라 공공데이터포털에 접속이 안 될 때가 있어 서버를 바꿔 최대 4번 시도합니다. 모두 실패하면 나중에 Run workflow로 다시 실행합니다.

수집에 실패하면 새로 게시하지 않으므로 기존 홈페이지는 유지됩니다.
저장소에 오랫동안 변경이 없으면 GitHub가 예약 실행을 끌 수 있습니다. Actions 탭에서 다시 켜면 됩니다.
