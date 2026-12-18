# FraudOps 백엔드 파드 이중화 검증

2026-12-18 KST에 Docker Desktop의 `docker-desktop` 컨텍스트와 `fraudops-local` 네임스페이스에서 검증했다. kind 단일 노드에 FastAPI 파드 두 개를 배치하고, 두 파드가 Redis 관리자 세션과 호스트 MySQL, MLflow 테스트 Registry를 공유하도록 구성했다.

| 항목 | 실행 환경 |
| --- | --- |
| Kubernetes | `v1.36.1`, kind 노드 1개 |
| 배포 | `fraudops-backend` Deployment, 복제본 2개 |
| 백엔드 이미지 | `fraudops-backend:kube-ha-local` |
| 실행 이미지 ID | `sha256:728d9c2974e6fa2cb6b3552030ff95b613c16d54f26136b4956591714c799946` |
| 서빙 모델 | MLflow `fraud-model` 숫자 버전 `1`, LightGBM |

## 검증 결과

| 검증 항목 | 확인 결과 |
| --- | --- |
| 모델 로드 및 일치 | 두 파드 모두 FastAPI `/health/model`에서 버전 `1`, 서빙 검증 샘플 5건, 최대 절대 오차 `0.0`을 반환했다. |
| 파드 간 관리자 세션 | A에서 로그인한 뒤 쿠키를 B의 관리자 대시보드에 전달했을 때 HTTP `200`을 반환했다. 로그아웃한 쿠키로 다시 조회했을 때는 HTTP `401`을 반환했다. |
| 파드 간 결제 멱등 재요청 | 같은 결제 입력과 `Idempotency-Key`를 A와 B에 순서대로 보냈을 때 HTTP `200`으로 같은 거래 ID, 적용 버전, 위험 점수, 판정 결과를 반환했다. |
| 파드 장애 전환 | A를 삭제하고 B만 준비된 상태에서 프론트 서비스 경유 관리자 세션 조회와 동일 거래의 멱등 재요청이 모두 HTTP `200`으로 응답했다. |
| 장애 중 신규 거래 점수 산출 | B만 준비된 상태에서 새 `Idempotency-Key`로 결제를 요청했다. 별도의 거래 ID가 생성됐으며, v1에서 위험 점수 `0.0366121`과 `PROCEED` 판정이 반환됐다. |
| 파드 간 이메일 OTP | 위험 점수 `78.2081605`인 새 거래에서 A가 로컬 Mailpit으로 인증 메일을 발송했다. B가 받은 코드를 검증해 같은 거래 ID를 `VERIFIED`·`PROCEED`로 전환했다. 별도 거래에서 A·B를 번갈아 오입력했을 때 처음 4회는 HTTP `422`, 다섯 번째는 같은 거래 ID의 `BLOCKED`·`EMAIL_OTP_FAILED`였다. |
| 모델 버전 교체·롤백 | 별도 MLflow Registry와 백엔드 Deployment에서 v1 → 검증용 v2 → v1을 실행했다. 각 단계의 두 파드에서 실제 응답 버전이 일치했고, 같은 결제 입력의 점수가 `0.0366121 → 0.3569062 → 0.0366121`로 바뀌었다. |
| 단일 노드 전체 장애 | kind 노드 컨테이너 전체를 `docker pause`로 일시 중지하자 Kubernetes API에 접속할 수 없었고 관제 웹의 모델 조회가 타임아웃됐다. 장애 주입 시작부터 약 5.4초 뒤 노드를 재개하자 FastAPI `2/2 Ready`와 관제 웹 모델 조회 HTTP `200`을 다시 확인했다. |
| 자동 복구 | Deployment가 삭제된 파드를 새 파드로 교체해 준비 상태 `2/2`에 도달했다. |
| 회귀 테스트 | 관리자 세션, 이메일 OTP, 관리자 재학습 API 테스트 8개가 통과했다. |

```text
Both pods serve model v1 with matching self-check: {'model_version': '1', 'n_samples': 5, 'max_abs_diff': 0.0}
Admin session issued on pod A is usable on pod B.
Payment through A and B reuses transaction ID, model v1, and the scored decision.
Frontend service preserved admin session and payment response with pod B alone.
New payment scored with pod B alone: version=1, risk_score=0.0366121, decision=PROCEED.
Deployment recovered to two ready backend pods.
Logout revokes the shared admin session.
Cross-pod OTP via local Mailpit: A sent, B verified, same transaction, risk=78.2081605, PROCEED.
Cross-pod OTP wrong attempts: four HTTP 422 responses, fifth same-transaction BLOCKED.
Isolated deployment: both pods served version 1, payment risk score 0.0366121.
Isolated deployment: both pods served version 2, payment risk score 0.3569062.
Isolated deployment: both pods served version 1, payment risk score 0.0366121.
Model rollback restored both v1 and the original payment score.
Entire node paused: control plane unavailable, frontend=TimeoutError.
Node resumed after 5.4 seconds of fault injection.
After recovery: Kubernetes reachable, backend 2/2 Ready, frontend model check HTTP 200 (v1).
```

## 재현 방법

[로컬 Kubernetes 실행 안내](../README.md)에 따라 배포한 뒤 작업공간 루트에서 실행한다. `--failover`를 지정하면 스크립트가 이 로컬 네임스페이스의 FastAPI 파드 한 개를 삭제하고, 남은 파드에서 응답과 복구를 확인한다. 검증 거래는 테스트 MySQL에 기록된다.

```powershell
.\.venv\Scripts\python.exe infrastructure\kubernetes\smoke-local.py --failover
kubectl --context docker-desktop -n fraudops-local get deployment fraudops-backend
kubectl --context docker-desktop -n fraudops-local get endpointslice -l kubernetes.io/service-name=fraudops-backend
```

## 모델 교체·롤백 검증 범위

팀 테스트 Registry에는 v1만 등록돼 있었다. 교체 시험에서는 v1의 LightGBM 트리 800개 중 처음 400개를 사용하는 별도의 검증 모델을 만들어, 서빙 샘플 기대 점수와 함께 격리 Registry에 v2로 등록했다. 이 시험은 모델 성능 평가와 별개로 Kubernetes 교체·복구 절차를 확인하기 위한 것이다.

격리 Deployment의 초기화 컨테이너와 API 컨테이너에 같은 숫자 버전을 지정해 롤링 갱신하고, `kubectl rollout undo`로 직전 Deployment 리비전을 적용했다. 각 단계가 끝난 뒤 두 파드에 직접 새 결제를 보내 실제 버전과 점수를 대조했다. 팀 Registry의 모델·별칭과 기존 서비스의 운영 버전은 그대로 유지했으며, 임시 Registry와 Deployment는 시험 후 제거했다.

## 서버 이중화 검토 문서와의 관계

[팀의 서버 이중화 검토 문서](../../../docs/FraudOps_서버_2중화_검토.pdf)의 V4 모델 일치, V5 세션 유지, V7 인스턴스 장애, V10 모델 교체·복구 절차를 검증했다. V3에서는 파드 간 순차 재요청을 확인했으며, 동시 호출 시험은 남아 있다.

노드 전체 장애 시험은 단일 노드가 멈추면 서비스가 중단되고, 노드 재개 후 복구된다는 점을 확인했다. 다른 노드가 요청을 이어받는 검증은 여러 노드에 분산 배치한 환경이 필요하다. 실제 재학습 후보로의 교체와 자동 승격 파이프라인도 별도 검증 범위다.
