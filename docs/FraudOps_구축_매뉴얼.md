# FraudOps 구축 매뉴얼

작성 서정길 · 2026-12-21

이 매뉴얼은 카드 결제 이상거래 탐지 시스템을 빈 PC에서 직접 구축하는 순서입니다. **1단계만 따라 해도 화면과 결제 판정을 볼 수 있고**, 뒤로 갈수록 실제 모델, DB, 배포, 재학습이 하나씩 붙습니다. 저장소 `935a5d9` 커밋을 기준으로 썼습니다.

## 전체 구조와 구축 순서

**쉬운 설명:** 가게를 여는 일과 비슷합니다. 계산대(화면·API)를 먼저 놓고, 감별사(모델)를 앉히고, 장부(DB)를 마련한 뒤, 정식 매장(Kubernetes)으로 옮깁니다.

```mermaid
flowchart LR
    S1["1단계<br/>화면과 API"] --> S2["2단계<br/>모델 학습"]
    S2 --> S3["3단계<br/>MySQL 저장"]
    S3 --> S4["4단계<br/>Kubernetes 배포"]
    S4 --> S5["5단계<br/>Airflow 재학습"]
```

| 단계 | 끝나면 할 수 있는 것 | 필요한 것 | 이 매뉴얼에서 실행 확인 |
| --- | --- | --- | --- |
| 1 | 모의 점수로 결제 판정과 관리자 화면 보기 | Python, Node.js | 확인함 |
| 2 | LightGBM 모델을 직접 학습하고 실제 점수로 판정 | IEEE-CIS 원본 데이터 | 확인함 |
| 3 | 거래와 판정을 MySQL에 저장 | MySQL 8.4 | 확인함 (새 임시 DB) |
| 4 | 백엔드 2대로 이중화 배포 | Docker Desktop, MLflow·SMTP 서버 | 팀 환경과 대조함, 새 PC에서 처음부터 설치는 미검증 |
| 5 | 확정 거래로 재학습하고 후보 모델 비교 | 4단계 완료, 확정 라벨 | 미검증 (코드와 문서 기준) |

결제 한 건은 아래 순서로 처리됩니다.

```mermaid
sequenceDiagram
    participant U as 결제 화면
    participant A as FastAPI
    participant M as 모델
    participant D as DB
    U->>A: 결제 요청 (금액, 거래 정보)
    A->>D: 현재 기준 점수 조회
    A->>M: 위험 점수 요청
    M-->>A: 0~100점
    A->>D: 거래, 점수, 판정 저장
    A-->>U: 승인 / 추가 인증 / 차단
```

| 점수 | 처리 | 응답 상태 |
| --- | --- | --- |
| 0~51 미만 | 정상 진행 | `PROCEED` · `LOW_RISK` |
| 51~71 미만 | 정상 진행하고 위험 신호 기록 | `PROCEED` · `RISK_SIGNAL` |
| 71~81 미만 | 추가 인증 | `AUTH_REQUIRED` |
| 81 이상 | 즉시 차단 | `BLOCKED` · `HIGH_RISK` |

51·71·81점은 초기 기준이며, 관리자 API로 바꿀 수 있습니다.

## 준비물과 소스 받기

**쉬운 설명:** 요리 전에 재료와 도구를 꺼내 두는 단계입니다. 버전이 다르면 뒤에서 모델 파일이 열리지 않을 수 있습니다.

```mermaid
flowchart LR
    G["소스 받기"] --> P["Python 3.13<br/>가상환경"]
    G --> N["Node.js<br/>화면 패키지"]
    P --> R["1단계 시작"]
    N --> R
```

| 준비물 | 버전 | 쓰는 단계 |
| --- | --- | --- |
| Windows PC | 메모리 8GB 이상 | 전체 |
| Git | 최신 | 전체 |
| Python | **3.13** | 1~4 |
| Node.js | 22 이상 (배포 이미지는 22, 확인한 PC는 26) | 1~3 |
| MySQL Server | 8.4 | 3~5 |
| Docker Desktop (Kubernetes 사용) | 최신 | 4~5 |
| [IEEE-CIS 데이터](https://www.kaggle.com/competitions/ieee-fraud-detection/data) | `train_transaction.csv`, `train_identity.csv` | 2, 4 |

데이터는 Kaggle에서 대회 규칙에 동의한 뒤 받습니다. 원본 파일은 수정하지 말고, 저장소에 올리지 않습니다.

명령은 모두 **PowerShell**에서 실행합니다. 따로 적지 않으면 위치는 저장소 폴더(`fraudops-mlops`)입니다.

```powershell
git clone https://github.com/GitJANG961013/fraudops-mlops.git
cd fraudops-mlops
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
```

화면 패키지도 설치합니다.

```powershell
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
```

**정상 결과:** 마지막에 `✓ built in …s`가 나옵니다.

## 1단계: 내 PC에서 화면과 API 먼저 띄우기

**쉬운 설명:** 모의 훈련입니다. 모델 대신 **입력한 금액을 그대로 점수로** 쓰므로, 75를 넣으면 75점이 됩니다. DB도 임시 파일을 써서 서버를 끄면 기록이 사라집니다.

```mermaid
flowchart LR
    B["브라우저<br/>localhost:5173"] --> V["화면 서버<br/>Vite"]
    V -->|"/api, /pay"| F["FastAPI<br/>내 IP:8010"]
    F --> T["임시 DB<br/>SQLite"]
```

**1. 내 IP 확인.** `ipconfig`를 실행해 `192.168.`, `10.`, `172.16~31.` 중 하나로 시작하는 IPv4 주소를 적어 둡니다. 관리자 로그인은 이 주소로 실행해야 켜집니다.

**2. API 실행.** 첫 번째 PowerShell 창에서 실행하고 그대로 둡니다. 키와 비밀번호는 실습용으로 직접 정한 값이며, 아래 `내_IP`만 바꿉니다.

```powershell
$env:FRAUDOPS_PG_KEY = "local-pg-key"
$env:FRAUDOPS_PASS_DEMO_KEY = "local-demo-key"
$env:FRAUDOPS_LAN_ADMIN_PASSWORD = "local-test-pass"
.\.venv\Scripts\python.exe -m backend.frontend_demo --lan-host 내_IP --mock-score
```

같은 네트워크의 다른 PC에서도 접속할 수 있으니, 실습이 끝나면 `Ctrl+C`로 끕니다.

**3. 화면 실행.** 두 번째 PowerShell 창에서 실행합니다. 결제 키는 API와 같은 값이어야 합니다.

```powershell
cd frontend
$env:FRAUDOPS_API_ORIGIN = "http://내_IP:8010"
$env:FRAUDOPS_PG_KEY = "local-pg-key"
$env:FRAUDOPS_PASS_DEMO_KEY = "local-demo-key"
npm.cmd run dev
```

**4. 연결 확인.** 세 번째 창에서 실행합니다.

```powershell
Invoke-RestMethod http://localhost:5173/api/health/ready
```

**정상 결과:** `database`가 `ready`로 나옵니다.

**5. 결제 판정 확인.** `http://localhost:5173/payment`에서 금액을 바꿔 가며 결제합니다.

| 입력 금액 | 점수 | 확인한 결과 |
| ---: | ---: | --- |
| 30 | 30 | 정상 진행 (`LOW_RISK`) |
| 55 | 55 | 정상 진행 + 위험 신호 (`RISK_SIGNAL`) |
| 75 | 75 | 추가 인증 요청 (`AUTH_REQUIRED`) |
| 81 | 81 | 즉시 차단 (`HIGH_RISK`) |

**6. 관리자 화면 확인.** `http://localhost:5173/admin`에서 아이디 `fraudops`와 위에서 정한 비밀번호로 로그인합니다. 방금 결제한 거래와 차단 알림이 보이면 1단계가 끝난 것입니다.

## 2단계: 최초 모델 학습

**쉬운 설명:** 감별사를 교육하는 단계입니다. 과거 거래와 정답(사기 여부)을 보여 주고, 처음 보는 거래의 위험도를 매기게 합니다.

```mermaid
flowchart LR
    A["원본 CSV"] --> B["Bronze<br/>원본 그대로 저장"]
    B --> C["Silver<br/>병합과 정제"]
    C --> D["Gold<br/>시간순 분할, 피처 변환"]
    D --> E["후보 모델 비교"]
    E --> F["MLflow 등록<br/>서빙 묶음 생성"]
```

거래를 무작위로 섞지 않고 **시간순으로** 나눕니다. 섞으면 미래 거래를 보고 과거를 맞히게 되어 성능이 실제보다 좋아 보입니다.

| 구간 | 일차 | 건수 | 용도 |
| --- | --- | ---: | --- |
| train | 1~101 | 356,216 | 학습 |
| valid | 102~130 | 88,957 | 모델 비교 |
| sim | 131~161 | 86,636 | 운영 상황 재현 |
| final | 162~182 | 58,731 | 최종 시험 (학습에 쓰지 않음) |

**1. 학습 패키지 설치.** 저장소 폴더에서 실행합니다.

```powershell
.\.venv\Scripts\python.exe -m pip install -r ml/requirements.txt
```

**2. 학습 실행.** 약 6분 걸립니다(CPU 4코어 기준). `RAW_DIR`은 CSV 두 개가 있는 폴더로 바꿉니다.

```powershell
cd ml
$env:RAW_DIR = "D:\데이터폴더"
..\.venv\Scripts\python.exe run_all.py
cd ..
```

**정상 결과**

| 확인할 출력 | 값 |
| --- | --- |
| `[silver]` | 590,540행 × 430칸 |
| `[gold] train` | 356,216건, 피처 470개 |
| LightGBM valid PR-AUC | 약 0.666 (등록된 v1은 0.6663, 다른 PC에서 다시 학습했을 때 0.6659) |
| 생성 폴더 | `ml/artifacts/models/1/`, `ml/mlflow/` |

PR-AUC는 사기를 놓치지 않으면서 정상 거래를 잘못 잡지 않는 정도를 함께 보는 점수입니다. 1에 가까울수록 좋습니다. PC마다 끝자리는 조금 다를 수 있습니다.

**3. 학습한 모델로 API 실행.** 1단계의 API를 끄고, 같은 창에서 `--mock-score` 대신 `--model-bundle ml`로 다시 실행합니다.

```powershell
.\.venv\Scripts\python.exe -m backend.frontend_demo --lan-host 내_IP --model-bundle ml
```

**4. 실제 점수 확인.** 이제 금액이 아니라 모델이 점수를 매깁니다.

```powershell
$h = @{ "X-API-Key" = "local-pg-key"; "Idempotency-Key" = "model-test-1" }
$body = @{ amount = 100; currency = "USD"; features = @{ TransactionDT = 9003825; card1 = 3154 } } | ConvertTo-Json
Invoke-RestMethod http://내_IP:8010/transactions -Method Post -Headers $h -ContentType "application/json" -Body $body
```

**정상 결과:** `model_version`이 `1`이고 `status`가 `PROCEED`입니다. 위험 점수는 직접 학습한 모델에서 10.4점, 등록된 v1에서 7.7점이 나왔습니다. 학습할 때마다 점수가 조금 달라지므로 같은 숫자가 아니어도 됩니다.

`ml/serving/example_predict.py`의 기대 점수는 등록된 v1 파일 기준입니다. 직접 학습한 모델에서는 `NG`가 나올 수 있습니다.

## 3단계: MySQL 구성

**쉬운 설명:** 메모지에 적던 기록을 정식 장부로 옮기는 단계입니다. 서버를 꺼도 거래와 판정이 남습니다.

```mermaid
flowchart LR
    T["transactions<br/>거래"] --> P["predictions<br/>점수, 모델 버전"]
    P --> D["decisions<br/>판정, 정책 버전"]
    T --> L["fraud_labels<br/>나중에 확정된 정답"]
    S["score_policies<br/>기준 점수"] -.->|"판정 기준"| D
```

**1. DB와 앱 계정 만들기.** MySQL Workbench나 `mysql` 창에 관리자 계정으로 접속해 실행합니다. 비밀번호는 직접 정한 값으로 바꿉니다. `012` 파일이 이 계정에 권한을 주므로 **계정을 먼저** 만들어야 합니다.

```sql
CREATE DATABASE IF NOT EXISTS fraudops CHARACTER SET utf8mb4;
CREATE USER IF NOT EXISTS 'fraudops_backend'@'localhost' IDENTIFIED BY '직접_정한_비밀번호';
```

**2. 테이블 만들기.** `database/` 폴더의 파일을 아래 순서대로 전체 실행합니다.

| 순서 | 파일 | 내용 |
| ---: | --- | --- |
| 1 | `003_service_schema_draft.sql` | 거래, 점수, 판정, 정답 |
| 2 | `009_pass_challenges.sql` | 추가 인증 이력 |
| 3 | `010_admin_alert_reads.sql` | 알림 읽음 표시 |
| 4 | `011_passkeys.sql` | 패스키, 거래 소유 계정 |
| 5 | `012_transaction_review_signals.sql` | 새 패턴 검토 사유 |
| 6 | `013_email_payment_codes.sql` | 이메일 인증번호 |
| 7 | `014_model_transitions.sql` | 모델 교체 이력 |
| 8 | `015_score_policies.sql` | 기준 점수 51·71·81 |

`001`, `002`, `004~008`은 원본 CSV를 DB에 넣고 검사하는 파일이라, 결제 기능만 쓸 때는 건너뛰어도 됩니다.

**3. 앱 계정 권한 주기.** 백엔드 코드가 실제로 읽고 쓰는 테이블을 기준으로 정리했습니다. 패스키 인증을 쓰려면 `passkey_credentials`와 `passkey_registrations` 권한을 따로 추가합니다.

```sql
GRANT SELECT, INSERT, UPDATE ON fraudops.transactions TO 'fraudops_backend'@'localhost';
GRANT SELECT, INSERT ON fraudops.predictions TO 'fraudops_backend'@'localhost';
GRANT SELECT, INSERT ON fraudops.decisions TO 'fraudops_backend'@'localhost';
GRANT SELECT ON fraudops.fraud_labels TO 'fraudops_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE ON fraudops.pass_challenges TO 'fraudops_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE ON fraudops.email_payment_codes TO 'fraudops_backend'@'localhost';
GRANT SELECT, INSERT ON fraudops.admin_alert_reads TO 'fraudops_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE ON fraudops.passkey_transactions TO 'fraudops_backend'@'localhost';
GRANT SELECT, INSERT, UPDATE ON fraudops.model_transitions TO 'fraudops_backend'@'localhost';
GRANT SELECT, INSERT ON fraudops.score_policies TO 'fraudops_backend'@'localhost';
```

**4. MySQL에 연결해 API 실행.** 2단계의 API를 끄고 같은 창에서 실행합니다.

```powershell
$env:FRAUDOPS_DB_USER = "fraudops_backend"
$env:FRAUDOPS_DB_PASSWORD = "직접_정한_비밀번호"
$env:FRAUDOPS_LAN_ADMIN_PASSWORD = "local-test-pass"
.\.venv\Scripts\python.exe -m backend.frontend_demo --lan-host 내_IP --model-bundle ml --mysql
```

**5. 저장 확인.** 2단계의 4번처럼 결제를 한 번 보낸 뒤 DB에서 조회합니다.

```sql
SELECT t.transaction_id, p.risk_score, d.response_status, d.policy_version
FROM fraudops.transactions t
JOIN fraudops.predictions p USING (transaction_id)
JOIN fraudops.decisions d USING (prediction_id);
```

**정상 결과:** 결제한 거래가 보이고 `policy_version`이 `v1-51-71-81`입니다. 등록된 v1과 `ml/serving/examples/`의 고위험 샘플로 시험했을 때는 99점으로 차단되고 관리자 알림에도 표시됐습니다.

## 4단계: Kubernetes 배포

**쉬운 설명:** 계산대를 두 대 놓는 단계입니다. 한 대가 멈춰도 다른 한 대가 결제를 이어받습니다. **이 단계는 장기욱님이 배포 스크립트와 현재 실행 중인 팀 테스트 환경에 대조했습니다. 새 PC에서 처음부터 설치하는 검증은 아직 하지 않았습니다.**

```mermaid
flowchart LR
    U["브라우저<br/>localhost:5175"] --> F["프론트"]
    F --> A["FastAPI 1"]
    F --> B["FastAPI 2"]
    A --> R["Redis<br/>로그인 세션"]
    B --> R
    A --> H["내 PC의<br/>MySQL, MLflow, SMTP"]
    B --> H
    W["Airflow<br/>localhost:8082"] --> H
```

**먼저 준비할 서버.** 팀 환경은 이미 운영 중인 테스트 서버를 씁니다. 서버 자체를 새로 설치하는 방법은 이 매뉴얼에서 다루지 않습니다.

| 서버 | 팀 환경에서 쓰는 것 | 배포 전에 준비할 것 |
| --- | --- | --- |
| MLflow | 기존 테스트 MLflow Registry | `fraud-model` 숫자 버전 `1`과 `serving/` 파일, FastAPI와 Airflow가 접속할 계정, CA 인증서 |
| SMTP (메일) | Windows PC에서 실행하는 Mailpit 테스트 메일 서버 | PC의 8465 포트에서 TLS로 응답하는지 확인, 서버 인증서 |

파드는 자기 안의 `localhost:8465` 중계기로 메일을 보내고, 중계기가 PC의 메일 서버로 전달합니다.

**1. DB 작업.** 3단계의 SQL을 `015`까지 모두 적용합니다. 기존 환경을 올리는 경우에도 **새 백엔드보다 `015`가 먼저**입니다. 적용하지 않으면 새 백엔드가 준비 상태가 되지 않습니다. 파드는 `host.docker.internal` 주소로 내 PC의 MySQL에 접속합니다. 팀 환경에서는 MySQL이 앱 계정을 `계정이름@localhost`로 인식했습니다. 다른 PC에서는 달라질 수 있으니, 파드에서 접속한 상태로 `SELECT CURRENT_USER();`를 실행해 나온 계정과 호스트에 권한을 줍니다. Airflow용 조회 계정도 따로 만들고 `transactions`, `fraud_labels`, `score_policies`의 `SELECT` 권한을 줍니다.

**2. 설정 파일 만들기.** 저장소의 `.venv` 폴더 안에 둡니다. 비밀번호가 들어가므로 Git에 올리지 않습니다. 설정 파일이 다른 작업 폴더에 있으면 `$env:FRAUDOPS_LOCAL_WORKSPACE`에 그 폴더의 절대 경로를 지정합니다. 이때는 3번의 `database/` 폴더도 그 작업 폴더 아래에서 찾습니다.

| 파일 (`.venv\` 아래) | 들어갈 항목 |
| --- | --- |
| `fraudops-integration-state\local-access.json` | `username`, `password`, `payment_test_key`, `email_demo_token`(공백 없이 32자 이상) |
| `fraudops-integration-state\local-db.json` | `username`, `password` |
| `fraudops-email-smtp.env` | `FRAUDOPS_SMTP_FROM`, `FRAUDOPS_SMTP_USER`, `FRAUDOPS_SMTP_PASSWORD`, `FRAUDOPS_EMAIL_DEMO_ADDRESS` |
| `fraudops-team-email-demo\demo-cert.pem` | SMTP 서버 인증서 |
| `fraudops-retraining-staging\backend-reader.env` | `MLFLOW_TRACKING_URI`, `MLFLOW_TRACKING_USERNAME`, `MLFLOW_TRACKING_PASSWORD` |
| `fraudops-retraining-staging\kyeongho-airflow.env` | 위와 같은 항목 (Airflow용 계정) |
| `fraudops-retraining-staging\mlflow-test-ca.pem` | MLflow 서버 인증서 |
| `fraudops-airflow-state\mysql.env` | `FRAUDOPS_DB_USER`, `FRAUDOPS_DB_PASSWORD` (조회 전용 계정) |

**3. 재생용 데이터 복사.** `train_transaction.csv`를 저장소의 `database/` 폴더에 둡니다. 없으면 배포 스크립트가 시작하지 않습니다.

**4. 이미지 만들기.** Docker Desktop에서 Kubernetes를 켭니다. kind 방식이면 **Show system containers**도 켭니다. 그다음 저장소 폴더에서 한 줄씩 실행합니다.

```powershell
docker build --build-context ml=./ml --tag fraudops-backend:kube-ha-local ./backend
docker build --file infrastructure/docker/frontend.Dockerfile --tag fraudops-frontend:integrated-8b6b809 ./frontend
docker build --file airflow/Dockerfile.retraining --tag fraudops-retraining:integrated-8b6b809 ./airflow
docker build --file infrastructure/docker/airflow-runtime.Dockerfile --tag fraudops-airflow-kube:integrated-8b6b809 .
```

**5. 배포.**

```powershell
.\.venv\Scripts\python.exe infrastructure\kubernetes\deploy-local.py --load-kind-images
```

관리자 화면에서 재학습을 요청하고 결과를 조회하려면 Airflow 연결 설정 파일을 만들어 옵션으로 추가합니다. 이 파일도 Git에 올리지 않습니다.

| 항목 | 값 |
| --- | --- |
| `FRAUDOPS_AIRFLOW_URL` | `http://fraudops-airflow:8080` (클러스터 내부 주소) |
| `FRAUDOPS_AIRFLOW_USERNAME`, `FRAUDOPS_AIRFLOW_PASSWORD` | 재학습 실행과 결과 조회 권한이 있는 Airflow 계정 |

```powershell
.\.venv\Scripts\python.exe infrastructure\kubernetes\deploy-local.py --load-kind-images --airflow-api-env 설정파일_경로
```

**6. 확인.**

```powershell
kubectl --context docker-desktop -n fraudops-local get pods
Invoke-RestMethod http://localhost:5175/api/health/model
```

**정상 결과:** 백엔드 파드 2개가 모두 준비 상태이고, 모델 버전이 `1`로 나옵니다. 화면은 `http://localhost:5175`, Airflow는 `http://127.0.0.1:8082`에서 엽니다.

**7. 장애 전환 실습.** 백엔드 한 대를 일부러 지우고 결제가 이어지는지 봅니다. 실습용 클러스터에서만 실행합니다.

```powershell
.\.venv\Scripts\python.exe infrastructure\kubernetes\smoke-local.py --failover
```

## 5단계: Airflow 재학습

**쉬운 설명:** 감별사의 보수 교육입니다. 새로 확정된 사례가 충분히 쌓였을 때만 다시 가르치고, 기존 모델보다 나은지 시험을 봅니다. **이 단계도 코드와 문서를 기준으로 정리했으며, 실행하지는 않았습니다.**

```mermaid
flowchart LR
    A["거래 조회"] --> B["데이터 확인"]
    B --> C{"라벨이<br/>충분한가"}
    C -->|"예"| D["후보 학습과 비교"]
    C -->|"아니요"| E["학습 생략"]
    D --> F["결과 정리"]
    E --> F
```

| 학습 시작 조건 | 기준 |
| --- | ---: |
| 새로 확정된 거래 (정상 + 사기) | 10,000건 이상 |
| 학습 데이터의 확정 사기 | 300건 이상 |

**1. 학습 기간과 라벨 출처 설정.** `fraudops-training-inputs` 설정에 아래 값을 넣고 Airflow를 다시 시작합니다. 시각은 모두 UTC이고, 기간을 나누는 네 시각은 자정이어야 합니다.

| 이름 | 뜻 |
| --- | --- |
| `FRAUDOPS_TRAIN_START` | 학습 시작 |
| `FRAUDOPS_TRAIN_END` | 학습 끝, 모델 선택 구간 시작 |
| `FRAUDOPS_CALIBRATION_END` | 선택 끝, 평가 구간 시작 |
| `FRAUDOPS_EVALUATION_END` | 평가 끝 |
| `FRAUDOPS_NEW_LABELS_AFTER` | 이 시각 뒤에 확정된 라벨을 새 라벨로 계산 |
| `FRAUDOPS_LABEL_SOURCES` | 믿을 라벨 출처 목록 (예: `["출처이름"]`) |

```powershell
kubectl --context docker-desktop -n fraudops-local edit configmap fraudops-training-inputs
kubectl --context docker-desktop -n fraudops-local rollout restart deployment/fraudops-airflow
```

**2. 실행.** Airflow에서 `fraudops_retraining`을 켜고, 실행할 때 아래 설정을 넣습니다. 거래 ID와 시각은 실제 값으로 바꿉니다. 자동 일정은 없으며 직접 실행하거나 관리자 화면에서 요청합니다.

```json
{
  "service_request": {
    "request_id": "practice-001",
    "selected_transaction_ids": [1],
    "reason": "재학습 실습",
    "as_of_time": "2026-12-21T09:00:00Z"
  },
  "candidate_model": "both"
}
```

**3. 결과 확인.** `finalize_result` 작업의 `return_value`를 봅니다.

| 결과 | 뜻 |
| --- | --- |
| `skipped` · `skipped_insufficient_labels` | 라벨이 부족해 학습을 생략함. **실습 환경에서는 이 결과가 정상** |
| `completed` | 학습과 비교가 끝남. 운영 모델이 바뀐 것은 아님 |
| `failed` | 작업 로그에서 원인 코드 확인 |

후보가 더 좋아도 자동으로 교체되지 않습니다. 관리자가 결과를 보고 승인해야 합니다.

## 문제 해결과 확인 범위

```mermaid
flowchart TD
    A["결제가 안 됨"] --> B{"/health/ready가<br/>ready인가"}
    B -->|"아니요"| C["DB 접속, 권한,<br/>015 적용 확인"]
    B -->|"예"| D{"응답 코드"}
    D -->|"401"| E["결제 키가<br/>양쪽 같은지 확인"]
    D -->|"422"| F["금액, 입력 형식 확인"]
    D -->|"200인데 보류"| G["모델 로드 상태 확인"]
```

| 증상 | 원인과 해결 |
| --- | --- |
| `Set FRAUDOPS_PG_KEY to a test key.` | 같은 창에서 환경 변수를 먼저 설정합니다. 새 창을 열면 다시 설정해야 합니다. |
| `--lan-host must be a private LAN IPv4 address.` | `127.0.0.1` 대신 `ipconfig`의 내부 IP를 씁니다. |
| 관리자 로그인 실패 | API를 켠 창에서 설정한 비밀번호와 같은지 확인합니다. 새 창에서 켰다면 비밀번호를 다시 설정합니다. |
| 5173 포트 사용 중 | 먼저 켜 둔 화면 서버를 끕니다. 다른 포트로 자동 변경되지 않습니다. |
| `Expected exactly one model…` | 학습을 여러 번 실행해 모델이 둘 이상입니다. 기존 `ml/mlflow`와 `ml/artifacts`를 다른 곳에 옮겨 보관하고 다시 학습합니다. |
| 결제 요청 `422` | 금액은 소수점 6자리까지입니다. 금액은 `features`가 아니라 `amount`에 넣습니다. |
| 새 백엔드가 준비되지 않음 | `015_score_policies.sql` 적용과 앱 계정의 조회 권한을 확인합니다. |
| 전처리 파일이 열리지 않음 | `ml/requirements.txt`의 고정 버전으로 다시 설치합니다. |

**직접 실행해 확인한 범위 (2026-12-21, Windows 11, Python 3.13):** 새로 받은 소스에서 패키지 설치, 화면 빌드, 1단계 결제 네 가지와 관리자 로그인, 2단계 모델 연결, 3단계 SQL 적용과 결제 저장. 3단계는 기존 DB를 건드리지 않고 임시 MySQL 8.4에서 시험했습니다. 화면은 API 응답과 페이지 연결까지 확인했고, 버튼을 직접 눌러 보지는 않았습니다.

**팀 환경에서 확인된 범위 (장기욱님 확인):** 4단계의 배포 명령과 설정 파일 목록, MLflow의 운영 모델 v1과 후보 모델 v2 조회, 파드에서 메일 서버까지의 TLS 연결과 정상 응답, 공용 테스트 DB의 `015` 적용과 Airflow 계정의 기준 점수 조회.

**미검증:** 새 PC에서 4단계를 처음부터 설치하는 과정, 5단계를 이 매뉴얼대로 따라 하는 과정, 패스키 인증.

### 참고 문서

- [프로젝트 README](../README.md)
- [최초 학습 실행](../ml/README.md)
- [MySQL 구성](../database/README.md)
- [기준 점수 정책](../backend/docs/score-policy.md)
- [Kubernetes 배포](../infrastructure/kubernetes/README.md)
- [Airflow 재학습](../airflow/README-service-retraining.md)
