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
| 자동 복구 | Deployment가 삭제된 파드를 새 파드로 교체해 준비 상태 `2/2`에 도달했다. |
| 회귀 테스트 | 관리자 세션, 이메일 OTP, 관리자 재학습 API 테스트 8개가 통과했다. |

```text
Both pods serve model v1 with matching self-check: {'model_version': '1', 'n_samples': 5, 'max_abs_diff': 0.0}
Admin session issued on pod A is usable on pod B.
Payment through A and B reuses transaction ID, model v1, and the scored decision.
Frontend service preserved admin session and payment response with pod B alone.
Deployment recovered to two ready backend pods.
Logout revokes the shared admin session.
```

## 재현 방법

[로컬 Kubernetes 실행 안내](../README.md)에 따라 배포한 뒤 작업공간 루트에서 실행한다. `--failover`를 지정하면 스크립트가 이 로컬 네임스페이스의 FastAPI 파드 한 개를 삭제하고, 남은 파드에서 응답과 복구를 확인한다. 검증 거래는 테스트 MySQL에 기록된다.

```powershell
.\.venv\Scripts\python.exe infrastructure\kubernetes\smoke-local.py --failover
kubectl --context docker-desktop -n fraudops-local get deployment fraudops-backend
kubectl --context docker-desktop -n fraudops-local get endpointslice -l kubernetes.io/service-name=fraudops-backend
```

## 서버 이중화 검토 문서와의 관계

[팀의 서버 이중화 검토 문서](../../../docs/FraudOps_서버_2중화_검토.pdf)의 V4 모델 일치, V5 세션 유지, V7 인스턴스 장애 항목을 로컬 Kubernetes 환경에서 검증했다. V3에서는 파드 간 **순차 재요청**을 확인했으며, 동시 호출 시험은 남아 있다. V10의 모델 교체·복구도 별도 검증이 필요하다. 이번 배포에서 같은 v1 이미지 구성을 롤링 갱신했고, 모델을 다른 숫자 버전으로 전환하는 시험은 수행하지 않았다.

장애 중 신규 거래의 점수 산출과 파드 간 이메일 OTP 발송·검증은 추가 검증 항목이다. 노드 전체 장애는 별도 노드로 구성한 환경에서 확인해야 한다.
