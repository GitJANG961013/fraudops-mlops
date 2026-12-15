# FraudOps 프론트 연동 인수인계

현재 추가 인증 연동 범위는 [결제 이메일 인증](email-checkout.md)입니다. 패스키는 후속 보안 과제로 관리합니다. 아래 `PASS_MOCK` 설명은 기존 모의 서버에서 결제 화면을 검증할 때 사용합니다.

## 팀 LAN 테스트 API · LightGBM v1

같은 팀 AP에 연결한 PC에서 사용합니다. **테스트 주소는 `192.168.0.35`입니다.** 백엔드 PC에는 기존 DHCP 주소와 함께 테스트용 보조 주소를 설정했습니다. 보조 주소는 임시 설정이며 PC를 재부팅하면 다시 설정해야 합니다.

| 항목 | 주소 |
| --- | --- |
| API 기본 주소 | `http://192.168.0.35:8000` |
| Swagger | [Swagger](http://192.168.0.35:8000/docs) |
| OpenAPI | [OpenAPI](http://192.168.0.35:8000/openapi.json) |
| 테스트 DB 준비 확인 | [준비 상태](http://192.168.0.35:8000/health/ready) |

관리자 아이디는 `fraudops`입니다. 테스트 비밀번호와 결제용 테스트 키는 팀 내 별도 채널에서 전달합니다. 로그인하면 서버가 유효 기간 1시간의 HttpOnly 세션 쿠키를 발급합니다. 서버를 재시작하면 로그인 세션은 초기화되고, 거래는 백엔드 PC의 MySQL `fraudops`에 유지됩니다. 기존 임시 SQLite의 거래는 MySQL로 이동하지 않습니다. 테스트 API는 사설망 HTTP와 테스트 계정용입니다. 서버 PC에서 방화벽 허용이 필요하면 같은 서브넷(`192.168.0.0/24`)에서 테스트 API(`192.168.0.35:8000/TCP`)로의 접근만 허용합니다.

| 기능 | 브라우저 요청 경로 | 기대 결과 |
| --- | --- | --- |
| 로그인 | `POST /api/admin/login` | JSON `{"username":"fraudops","password":"<테스트 비밀번호>"}`. 성공 시 200과 사용자 이름·세션 쿠키, 잘못된 자격 증명은 401 |
| 세션 확인 | `GET /api/admin/me` | 세션이 유효하면 200과 `{"username":"fraudops"}`, 없거나 만료됐으면 401 |
| 로그아웃 | `POST /api/admin/logout` | 204. 서버 세션 폐기 후 같은 쿠키로 조회하면 401 |
| 관리자 데이터 | `GET /api/admin/dashboard`, `GET /api/admin/transactions`, `GET /api/admin/alerts` 및 거래 상세·읽음 처리 | 로그인 쿠키를 사용합니다. 관리자 API 키는 필요하지 않습니다. |

API가 기동된 뒤 프론트 개발 서버에서 `/api` 프록시 대상에 `http://192.168.0.35:8000`을 지정하고, 접두어를 제거해 백엔드에 전달합니다. Vite에서는 `target`, `changeOrigin: true`, `rewrite: (path) => path.replace(/^\/api/, '')`를 설정합니다. 브라우저에서는 `/api/...` 상대 주소를 사용하세요. `localhost:5173`과 `127.0.0.1:5173` 개발 Origin이 허용됩니다. 프론트 포트를 바꾸면 해당 Origin을 API 실행 시 `--frontend-origin`으로 추가합니다.

`192.168.0.35`를 할당받은 백엔드 PC에서 저장소 루트로 이동해 아래 명령을 실행합니다. 시작 시 표시되는 프롬프트에 테스트 관리자 비밀번호를 입력합니다. 이 명령은 LAN 주소에만 바인딩합니다.

```powershell
$keyPath = '.venv/fraudops-lan-pg-key.txt'
if (-not (Test-Path -LiteralPath $keyPath)) {
    [guid]::NewGuid().ToString('N') | Set-Content -NoNewline -Encoding ASCII -LiteralPath $keyPath
}
$env:FRAUDOPS_PG_KEY = Get-Content -Raw -LiteralPath $keyPath
$env:FRAUDOPS_DB_HOST = '127.0.0.1'
$python = (Resolve-Path '.venv/Scripts/python.exe').Path
& $python -m dotenv -f backend/.env run --no-override -- $python -m backend.frontend_demo --lan-host 192.168.0.35 --port 8000 --mysql --model-bundle 'docs/취합/fraudops-model-v1'
```

시작 명령은 프로젝트 가상환경의 `python-dotenv`를 사용해 `backend/.env`의 MySQL 접속 설정을 읽습니다. `--mysql`은 기존 스키마를 사용합니다. 이 프로세스는 인수인계된 모델 산출물 **v1**을 사용합니다. 공유 Registry의 별칭을 바꾸더라도 이 LAN 인스턴스의 모델은 바뀌지 않습니다. 실제 v1 샘플은 이 주소에서 검증하고, 추가 인증 경계는 아래 모의 환경에서 75점으로 확인할 수 있습니다.

IEEE 샘플을 결제 API로 재생할 때는 `TransactionAmt`를 `amount`로 옮기고 소수점 이하 6자리 이내로 정규화합니다. `features`에서 `TransactionID`, `TransactionAmt`, `isFraud`, `label_status`를 제외합니다.

## 팀 LAN 75점 모의 결제

| 항목 | 설정 |
| --- | --- |
| API와 Swagger | `http://192.168.0.35:8010` · [Swagger](http://192.168.0.35:8010/docs) |
| 판정값 | 요청 금액을 0~100점 모의 위험도로 사용합니다. 응답의 `model_version`은 `demo`입니다. |
| 저장 | 모의 결제 전용 임시 SQLite에 저장합니다. 실모델 MySQL과 거래 번호를 공유하지 않습니다. |
| 인증 | 현재 `PASS_MOCK` 방식으로 화면과 상태 전이를 검증합니다. 브라우저의 실제 패스키 등록·검증은 별도 환경에서 연동합니다. |

백엔드 PC에서 다음처럼 시작합니다. 기존 결제 테스트 키를 사용하고, 모의 인증 결과 API에는 별도의 테스트 키를 사용합니다.

```powershell
$env:FRAUDOPS_PG_KEY = (Get-Content -Raw -LiteralPath '.venv/fraudops-lan-pg-key.txt').Trim()
$env:FRAUDOPS_PASS_DEMO_KEY = (Get-Content -Raw -LiteralPath '.venv/fraudops-lan-mock-pass-key.txt').Trim()
.\.venv\Scripts\python.exe -m backend.frontend_demo --lan-host 192.168.0.35 --port 8010 --mock-score
```

개발 프록시를 8010으로 지정하고 `POST /api/transactions`에 `{"amount":75,"currency":"USD","features":{}}`를 전송합니다. 새 결제마다 `Idempotency-Key`를 지정합니다. 75점은 `AUTH_REQUIRED`와 `authentication.method=PASS_MOCK`을 반환합니다. 인증 완료까지 시험할 때는 모의 인증 서버가 같은 거래와 `challenge_id`에 대해 `POST /demo/pass/{transaction_id}/{challenge_id}`로 `{"result":"verified"}`를 제출합니다. 이 요청의 `X-API-Key`에는 별도 모의 인증 키를 사용합니다. 두 키 모두 개발 서버 환경에서 주입합니다.

2026년 12월 15일 호스트 PC 검증에서 75점 거래는 같은 ID에서 `AUTH_REQUIRED → VERIFIED/PROCEED`로 바뀌었고, 81점 거래는 `BLOCKED`로 응답했습니다. 8010/TCP는 같은 AP의 `192.168.0.0/24`에서 접근할 수 있도록 방화벽을 설정했습니다.

## 프론트 PC의 별도 모의 테스트 환경

아래 명령을 백엔드 소스를 받은 프론트 담당자 PC의 저장소 루트에서 실행합니다. 같은 PC의 프론트 개발 서버가 백엔드 `http://127.0.0.1:8010`에 요청을 전달합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
$env:FRAUDOPS_ADMIN_KEY = [guid]::NewGuid().ToString('N')
$env:FRAUDOPS_PG_KEY = [guid]::NewGuid().ToString('N')
.\.venv\Scripts\python.exe -m backend.frontend_demo
```

- Swagger는 `http://127.0.0.1:8010/docs`, 명세는 `http://127.0.0.1:8010/openapi.json`, 준비 확인은 `http://127.0.0.1:8010/health/ready`입니다.
- 생성한 키는 프론트 개발 서버가 동작하는 **로컬 서버 환경**에도 같은 값으로 전달합니다. 브라우저는 상대 경로 `/api/...`를 사용하고, 개발 서버에서 `/api` 접두어를 제거해 FastAPI에 전달합니다. 서버 환경 변수의 키는 브라우저 코드나 `VITE_*` 변수에 넣지 않습니다. 프론트 개발 서버도 루프백에 바인딩합니다.
- 이 환경은 실제 FastAPI 거래·관리자 라우트와 임시 DB를 사용합니다. 점수는 모의 점수이며 응답의 `model_version`은 `demo`입니다. 백엔드를 정상 종료하면 임시 DB가 정리됩니다.

| 검증 항목 | 요청 또는 기준 |
| --- | --- |
| 정상·추가 인증·즉시 차단 | 각각 `amount` 50, 75, 81로 `POST /transactions`. `currency=USD`, `features={}`, 거래별로 다른 `Idempotency-Key` 사용. 기대 상태는 `PROCEED`, `AUTH_REQUIRED`, `BLOCKED`입니다. |
| 관리자 초기 화면 | `GET /admin/dashboard`, `GET /admin/transactions`, `GET /admin/alerts?unread_only=false` |
| 고위험 거래 확인 | 알림의 `transaction_id`로 `GET /admin/transactions/{transaction_id}`를 조회하고 결제 응답과 비교 |
| 읽음 처리 | 알림의 `alert_id`로 `POST /admin/alerts/{alert_id}/read`를 호출하고, 알림과 대시보드를 다시 조회 |
| 오류 처리 | 키가 없으면 관리자 API가 `401`을 반환하는지, 없는 거래는 `404`인지 확인 |

결제 요청에는 결제 테스트 키를, 관리자 API에는 관리자 테스트 키를 서버에서 `X-API-Key`로 전달합니다. 관리자 화면에 나온 거래 번호는 백엔드 응답의 `transaction_id`로 확인합니다. 모의 점수와 실제 LightGBM 샘플 결과는 각각 어떤 환경에서 나온 값인지 표시합니다.

## 연동 검증 순서

1. 팀원 PC에서 LAN 준비 상태 URL을 열어 HTTP 200을 확인합니다.
2. 프론트에서 로그인 후 세션 확인, 새로고침, 고위험 알림에서 동일 거래 상세 열기, 읽음, 로그아웃을 확인합니다.
3. [모델 검증 샘플](../ml/docs/input-contract.md#샘플-요청-mlservingexamples)로 정상 2건과 차단 1건을 확인합니다. 실제 v1 응답의 `model_version`, 판정, 발급된 거래 ID를 함께 남깁니다.

평가 자료는 `docs/evaluation/`에 남깁니다. 대표 거래의 API 응답과 화면 캡처에 같은 거래 ID, 테스트 환경, 실행 시각, 커밋을 기록합니다.

## MySQL 재학습 연동 계약 초안

- 관리자 목록이나 거래 상세에서 선택하는 값은 **`fraudops.transactions.transaction_id`**입니다. 관리자 웹에서는 거래 ID 배열과 검토 사유를 보내고, 백엔드나 Airflow에서 DB의 실제 입력과 확정 정답을 조회합니다.
- 모델 입력은 `transactions.model_features`와 `amount`, 거래 시각은 `transactions.created_at`입니다. 확정 정답·출처·확보 시각은 같은 거래 ID의 `fraud_labels.is_fraud`, `label_source`, `labeled_at`에서 조회합니다. 라벨이 아직 없으면 학습에서 제외합니다.
- 재학습 건수 조건은 기존 학습 범위의 전체 신규 확정 데이터에 적용합니다. 선택 거래는 검증 후 포함하며, 이미 포함된 거래를 중복 집계하지 않습니다. [기존 재학습 내보내기 방법](retraining-candidate.md#mysql-스냅샷과-운영-모델-비교)
- 로컬 Airflow에는 별도 읽기 전용 DB 계정을 연결했습니다. 백엔드의 관리자 화면에서는 새 패턴 마이그레이션을 적용한 뒤 거래와 확정 라벨 상태를 대조합니다.

## 관리자 검토 대상 조회

FastAPI는 결제에 사용한 모델의 전처리 목록으로 브라우저(`id_31`), 기기(`DeviceInfo`), 해상도(`id_33`), 운영체제(`id_30`), 카드 구분 코드(`card1`)의 새 값을 확인합니다. 결제 점수와 기존 정책의 판정은 그대로 사용하고, 검토 사유는 같은 거래의 별도 기록으로 저장합니다. 기록이 없는 과거 거래는 빈 검토 사유 목록으로 반환합니다.

| 기능 | 프론트 요청 |
| --- | --- |
| 검토 대상 목록 | `GET /api/admin/transactions?review_only=true` |
| 특정 거래의 검토 사유 확인 | `GET /api/admin/transactions/{transaction_id}?include_review=true` |
| 다음 목록 | 응답에 `next_before_id`가 있을 때 같은 목록 조건에 `before_id`를 추가 |

기존 관리자 거래 응답에 다음 필드를 추가했습니다. 아래는 예시 응답의 일부입니다.

```json
{
  "transaction_id": 123,
  "status": "PROCEED",
  "review_reasons": ["NEW_CATEGORY:id_31=새 브라우저 값"],
  "review_model_version": "1",
  "review_detected_at": "2026-12-14T08:30:00+00:00",
  "label_status": "pending",
  "is_fraud": null,
  "labeled_at": null
}
```

- 검토 사유는 결제 판정 옆에 별도로 표시합니다. 사유 문자열은 일반 텍스트로 렌더링합니다.
- `label_status=confirmed`면 `is_fraud=true`는 확정 사기, `false`는 확정 정상입니다. `pending`이면 학습 선택을 보류하고 `미확정`으로 표시합니다.
- 관리자 조회 API는 로그인 세션을 사용합니다. 검토 사유와 라벨은 모의 결제 요청자 응답에는 포함하지 않습니다.
- DB에는 [새 패턴 테이블 마이그레이션](../database/012_transaction_review_signals.sql)을 먼저 적용합니다. 재학습 요청과 결과 조회는 선택 거래를 받는 Airflow 계약이 연결된 뒤 활성화합니다.
- 별도 LAN 테스트 인스턴스에서 실제 v1에 학습 목록에 없는 브라우저 값을 넣어 검토 사유가 같은 거래 번호에 기록되는 것을 확인했습니다. 거래 상세와 검토 전용 목록에 같은 사유가 표시됐고 결제 판정 응답은 기존 형식을 유지했습니다.
- 2026년 12월 15일 `.35:8000`의 MySQL 연결 환경에 반영했습니다. **거래 5번**은 v1에서 `PROCEED`, 라벨은 `pending`이며 검토 목록과 상세에서 동일한 새 브라우저 사유를 확인했습니다.

## 백엔드 확인 기록 · 2026-12-14 (KST)

- 기존 로컬 FastAPI `127.0.0.1:8000`에서 `/health`, `/health/ready`, `/openapi.json`과 테스트 키를 사용한 관리자 대시보드 조회가 HTTP 200을 반환했습니다. 호스트의 LAN 주소로 같은 포트에 접속했을 때는 연결이 거부됐습니다.
- 별도 모의 환경 `127.0.0.1:8010`에서 정상·추가 인증·고위험 차단과 키 누락 시 HTTP 401을 확인했습니다. 차단 거래와 알림·상세의 거래 ID가 일치했고, 읽음 처리 전후 미확인 수는 1건에서 0건으로 줄었습니다.
- 로컬 v1 모델 파일을 직접 로드해 기대 점수가 포함된 샘플 5건을 비교했습니다. 최대 절대 오차는 0이었습니다.
- 이전 LAN 테스트 주소 `192.168.0.34`의 인스턴스를 종료했고, `192.168.0.35`에서 새 테스트 인스턴스를 확인했습니다. 호스트 PC에서 준비 상태, Swagger, 로그인, 세션 조회, 로그아웃 후 조회 거부까지 검증했습니다. v1 샘플은 거래 1·2가 각각 0.1119321점·0.0366121점으로 통과했고, 거래 3은 99.9711015점으로 차단됐습니다. 거래 3은 프론트 검증용 미확인 알림으로 남겼습니다. 팀원 PC에서의 브라우저 연동은 팀원이 확인할 항목입니다.
- 이후 동일 LAN API를 MySQL `fraudops`로 전환했습니다. 전환 후 새 테스트 거래 **4번**이 모델 **v1**, **99.9711015점**, `BLOCKED`로 응답했고, 관리자 상세·알림 ID와 MySQL의 거래·예측·판정 기록이 일치했습니다. 확인 시점에 `fraud_labels`에는 확정 라벨이 0건이었습니다. 거래 4번은 API와 DB의 저장 검증용입니다.
