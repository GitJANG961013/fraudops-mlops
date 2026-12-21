# FraudOps Docker Desktop Kubernetes

Docker Desktop의 `docker-desktop` 컨텍스트와 `fraudops-local` 네임스페이스를 사용한다. 이 PC의 기존 MySQL, MLflow 테스트 Registry, 테스트 SMTP를 사용한다.

```text
브라우저 localhost:5175 → 프론트 서비스 → FastAPI 서비스 → FastAPI 파드 2개
                                                              ├─ Redis 세션 서비스
                                                              ├─ 호스트 MySQL·MLflow
                                                              └─ 파드 내부 SMTP 릴레이 → 호스트 SMTP
브라우저 localhost:8082 → Airflow 서비스 → 호스트 MySQL·MLflow
```

| 워크로드 | 로컬 Docker 이미지 |
| --- | --- |
| 프론트 | `fraudops-frontend:integrated-8b6b809` |
| FastAPI / SMTP 릴레이 | `fraudops-backend:kube-ha-local` |
| 관리자 세션 | `redis:7.4-alpine` |
| Airflow | `fraudops-airflow-kube:integrated-8b6b809` |

프론트의 `/api`와 `/pay` 요청은 쿠버네티스 내부의 FastAPI 서비스로 전달된다. 관리자·결제 인증 설정은 로컬 설정 파일에서 Kubernetes Secret으로 로드된다. Airflow 이력과 거래 재생용 CSV는 각각 별도 PVC에 보관된다.

FastAPI 파드 두 개는 Redis에서 관리자 세션과 로그인 시도 제한을 공유한다. 세션 TTL은 1시간이다. 두 파드는 같은 MLflow 숫자 버전 `1`을 불러오고, 서빙 샘플 점수를 검증한 뒤 요청을 받는다. Redis는 로컬 시연용 단일 인스턴스이며 Redis가 재시작되면 관리자 재로그인이 필요하다.

## 로컬 설정 파일

배포 스크립트는 아래 파일을 로컬 작업공간의 `.venv`에서 읽는다. 저장소 체크아웃과 설정 파일이 있는 작업공간이 다르면 `FRAUDOPS_LOCAL_WORKSPACE`를 설정 파일이 있는 작업공간의 절대 경로로 지정한다. Redis 비밀번호는 첫 배포 때 생성하며 이후 배포에서는 기존 Secret의 값을 재사용한다.

| 상대 경로 | 용도 |
| --- | --- |
| `fraudops-integration-state/local-access.json` | 로컬 관리자 및 결제 시연 설정 |
| `fraudops-integration-state/local-db.json` | 호스트 MySQL 접속 설정 |
| `fraudops-email-smtp.env`와 `fraudops-team-email-demo/demo-cert.pem` | 테스트 SMTP 접속 설정과 TLS 인증서 |
| `fraudops-retraining-staging/backend-reader.env`, `kyeongho-airflow.env`, `mlflow-test-ca.pem` | MLflow 조회·재학습 접속 설정과 TLS 인증서 |
| `fraudops-airflow-state/mysql.env` | Airflow의 확정 거래 조회 계정 |

### Airflow 메일 전송 인계

Kubernetes Airflow 런타임 이미지에서 `from backend.smtp_mail import send_mail`로 공통 SMTP 함수를 가져옵니다. DAG에서 `send_mail(to=주소, subject=제목, body=본문)`을 호출하면 한 통을 전송하며, 전송 실패는 `OSError`로 전달됩니다. 결제 OTP도 이 함수를 사용합니다.

배포 스크립트는 기존 로컬 SMTP 파일의 발신 주소와 인증 설정을 Airflow 전용 Secret에 연결합니다. Airflow는 파드 내부 릴레이와 SMTP 전용 CA 파일을 사용합니다. 실패 알림을 받을 주소가 확정되면 같은 로컬 파일에 `FRAUDOPS_ALERT_EMAIL_TO`를 추가합니다. 기존 파드가 있으면 Secret 갱신 후 Airflow Deployment를 재시작할 때 새 환경 변수가 반영됩니다.

재학습 최종 실패 콜백은 공통 함수를 호출합니다. 테스트 수신 주소를 설정한 뒤 지정한 실패 Run에서 메일 한 통이 도착하는지 확인합니다. 수신 증빙에는 DAG ID와 Run ID를 남기고 SMTP 인증 정보나 거래 데이터는 포함하지 않습니다.

Airflow 실행 컨테이너의 `FRAUDOPS_REFERENCE_VERSION=champion`은 새 서비스 재학습 요청을 시작할 때 MLflow의 현재 champion 숫자 버전을 조회합니다. 같은 요청은 재시도해도 처음 해석한 버전을 사용합니다. Airflow 초기화 컨테이너의 숫자 버전과 초기 입력 스키마는 그대로 사용합니다. 승격할 모델의 서빙 묶음은 Airflow의 `FRAUDOPS_MODEL_ARTIFACTS/<숫자 버전>/`에서도 접근할 수 있어야 합니다.

## 시작

1. Docker Desktop의 **Kubernetes**에서 로컬 클러스터를 시작한다. [Docker Desktop Kubernetes 안내](https://docs.docker.com/desktop/use-desktop/kubernetes/)
2. **새 백엔드를 배포하기 전에** 대상 MySQL에 [015 정책 마이그레이션](../../database/015_score_policies.sql)을 적용한다. 신규 환경은 [DB 실행 순서](../../database/README.md#파일과-실행-순서)에 따라 선행 SQL도 적용한다. `fraudops.score_policies`에 FastAPI 계정의 `SELECT`·`INSERT`와 Airflow 계정의 `SELECT`를 부여하고, 각 계정으로 최신 정책 행을 조회해 확인한다. 초기 설치라면 51·71·81점이 조회된다. 정책 테이블이나 현재 정책 행을 조회할 수 없는 상태에서는 새 백엔드의 `/health/ready`와 신규 결제 요청이 `503`을 반환한다. [정책 API 적용 순서](../../backend/docs/score-policy.md#적용-및-연동)
3. kind 모드에서는 클러스터 설정의 **Show system containers**를 켜서 Docker CLI에서 노드에 접근할 수 있게 한다. 프로젝트 루트에서 새 백엔드 이미지를 빌드한 뒤, 준비된 프론트·Airflow 이미지와 함께 노드에 가져와 배포한다.

   배포 전에 IEEE-CIS 원본 `train_transaction.csv`를 로컬 작업공간의 `database/`에 둔다. 배포 스크립트는 파일이 없거나 비어 있으면 클러스터를 변경하기 전에 종료한다. 프론트 파드가 준비되면 원본을 재생용 PVC로 복사한다. [원본 데이터 준비](../../docs/ml-initial-training.md#2-데이터-위치-저장소-밖)

   ```powershell
   docker build --build-context ml=./ml --tag fraudops-backend:kube-ha-local ./backend
   .\.venv\Scripts\python.exe infrastructure\kubernetes\deploy-local.py --load-kind-images
   ```

   프론트·Airflow 이미지가 없는 경우 저장소 루트에서 함께 준비한다.

   ```powershell
   docker build --file infrastructure/docker/frontend.Dockerfile --tag fraudops-frontend:integrated-8b6b809 ./frontend
   docker build --file airflow/Dockerfile.retraining --tag fraudops-retraining:integrated-8b6b809 ./airflow
   docker build --file infrastructure/docker/airflow-runtime.Dockerfile --tag fraudops-airflow-kube:integrated-8b6b809 .
   ```

   이미지가 노드에 준비된 경우 `--load-kind-images`를 생략할 수 있다. 재빌드한 이미지를 실행 중인 배포에 적용하려면 이미지를 가져온 뒤 백엔드 Deployment를 롤링 재시작한다.

4. 새 FastAPI 파드의 `/health/ready`가 응답하는지 확인하고 프론트 `http://localhost:5175/`와 Airflow `http://127.0.0.1:8082/`를 연다. 프론트 로그인은 로컬 관리자 설정의 계정을 사용한다.

## 거래 재생과 응답 시간

로컬 시연 DB에 테스트 거래를 저장해도 되는 환경에서 아래 명령을 실행한다. 프론트 포트 포워딩을 통해 원본의 정상 거래 80건과 사기 거래 20건을 차례로 전송한다. 결과 JSON에는 요청별 지연과 거래 ID가 들어간다. [12월 21일 측정 기록](evidence/backend-replay-2026-12-21.md)

```powershell
python infrastructure/kubernetes/measure-replay.py --reference-ms 200
```

배포 상태는 `kubectl --context docker-desktop -n fraudops-local get pods,svc,pvc`로 확인한다. 첫 후보 학습 전에 실제 확정 라벨 출처와 UTC 집계 기준을 `fraudops-training-inputs` 설정에 넣어야 한다.

## 백엔드 확인

```powershell
kubectl --context docker-desktop -n fraudops-local get deployment fraudops-backend
kubectl --context docker-desktop -n fraudops-local get endpointslice -l kubernetes.io/service-name=fraudops-backend
Invoke-RestMethod http://localhost:5175/api/health/model
```

Deployment가 `2/2`이고 모델 확인 경로가 `model_version: 1`을 반환하는지 확인한다. 단일 노드 구성에서 확인할 수 있는 범위는 백엔드 파드 장애 전환이다. PC나 노드 일시 중단에 대비하려면 별도의 장애 영역이 필요하다.

검증 스크립트는 각 파드에 직접 요청해 모델 버전과 공유 세션을 확인하고, 같은 모의 결제 요청의 거래 ID와 판정을 대조한다. `--failover`는 두 파드 중 한 개를 삭제한 뒤 남은 파드를 통한 응답과 Deployment 복구를 확인한다. 로컬 테스트 클러스터에서만 실행한다.

```powershell
.\.venv\Scripts\python.exe infrastructure\kubernetes\smoke-local.py
.\.venv\Scripts\python.exe infrastructure\kubernetes\smoke-local.py --failover
```

[백엔드 이중화 검증 기록](evidence/backend-failover.md)

## MLflow 연동과 배포 범위

파드의 초기화 컨테이너는 MLflow Registry에서 지정한 `fraud-model` 숫자 버전의 `serving/` 산출물을 가져온다. FastAPI는 같은 버전의 모델과 전처리 묶음을 로드한 뒤 샘플 검증이 끝나면 서비스를 시작한다. 이 구성의 배포 버전은 `local-stack.yaml`에 지정한 `1`이다.

재학습 DAG는 조건을 통과한 후보를 `@challenger`로 등록할 수 있다. 서비스 요청의 비교 결과는 별도로 검토한다. 관리자 API `GET /admin/models/current`는 Registry의 `champion`을 `registry_version`으로, `challenger`를 `challenger_version`으로, 실제 서빙 상태를 `serving`으로 반환한다. 후보 별칭이 없거나 Registry 조회가 실패하면 해당 버전 필드는 `null`이다. 승격 요청에는 후보의 숫자 버전과 승인 사유가 필요하다. [Airflow 재학습 실행 안내](../../airflow/README-service-retraining.md)

팀 테스트 Airflow에서 LightGBM 후보를 `@challenger` 버전 `2`로 등록하고 샘플 5건의 점수를 대조했다. [백엔드 후보 등록 및 DB 조회 검증](evidence/backend-challenger-registration.md)

## 관리자 승격·복구 활성화

1. [014 마이그레이션](../../database/014_model_transitions.sql)을 테스트 MySQL에 적용하고, 배포에서 사용하는 앱 DB 계정에 `fraudops.model_transitions`의 `SELECT`, `INSERT`, `UPDATE` 권한을 부여한다.
2. 갱신한 백엔드와 프론트 이미지를 위 방식으로 빌드한다. 테스트 Registry에서 `fraud-model`의 `champion`을 갱신할 수 있는 서비스 계정의 `MLFLOW_TRACKING_*` 설정 파일을 저장소 밖에 둔다.
3. 위 배포 명령에 `--model-rollout-mlflow-env <설정 파일>`을 추가한다. 이 옵션은 전환 작업자와 모델 관리 버튼을 활성화한다. 전환 작업자만 지정한 Registry 계정과 백엔드 Deployment 수정 권한을 사용한다.

기존 클러스터를 갱신할 때도 배포 스크립트가 `fraudops-bootstrap`의 초기화 파일과 연결 설정을 먼저 반영한 뒤 워크로드를 적용한다. 백엔드 Deployment만 수동으로 갱신할 때는 `fraudops-bootstrap`의 `fetch-model-bundle.py`도 현재 저장소 버전인지 확인한다. 초기화 컨테이너와 API는 모두 파드의 `fraudops/model-version` 주석을 따라야 한다. 이 값이 서로 다르면 새 파드의 모델 디렉터리에 목표 버전 파일이 없어 준비 상태에 도달하지 못할 수 있다. [팀 Registry 승격·복구 결과](evidence/backend-team-model-rollout-2026-12-21.md)

승격 엔드포인트는 현재 버전, 목표 버전, 사유와 로그인한 관리자를 기록한다. 별도 작업자가 백엔드 파드를 롤링 교체하고, 서비스에 등록된 각 파드의 `/health/model`에서 목표 버전을 확인한 뒤 Registry `champion`을 변경한다. 중간에 실패하면 이전 버전의 서빙 상태와 별칭을 복원한다. 작업자 재시작 후에도 진행 중이거나 복원 중인 요청을 이어서 처리한다.

복구 버튼은 마지막 완료 이력에 기록된 이전 버전을 적용한다. 배포를 다시 적용하더라도 작업자가 기록한 버전에는 파드 템플릿의 `fraudops/model-version` 주석을 사용한다. 관리자 화면의 전환 이력에서 요청자, 사유, 이전·목표 버전, 시각, 처리 상태를 확인할 수 있다.
