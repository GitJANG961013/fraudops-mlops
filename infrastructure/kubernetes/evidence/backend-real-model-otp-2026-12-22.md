# 실제 LightGBM 결제 판정과 이메일 추가 인증

2026-12-22 09:37 KST에 팀 테스트 Kubernetes `fraudops-local`에서 결제 한 건을 시연했습니다. `/health/model`은 LightGBM 서빙 버전 `1`, 샘플 5건 일치, 최대 점수 차이 `0.0`을 반환했습니다. 재현 입력은 v1 서빙 샘플의 피처를 사용한 **0 USD 테스트 거래**입니다. 결제 API 응답에 기록된 정책 버전은 `draft-v1-block-81`입니다. [재현용 결제 입력](backend-real-model-otp-request-2026-12-22.json)

| 단계 | HTTP | 거래 ID | API 상태 | 인증 상태 | 개별 응답 시간 |
| --- | ---: | ---: | --- | --- | ---: |
| `POST /transactions` | 200 | `130` | `AUTH_REQUIRED` · `EMAIL_OTP_REQUIRED` | `EMAIL_OTP` · `PENDING` | 349.96ms |
| `POST /transactions/130/email/send` | 200 | `130` | `AUTH_REQUIRED` | `PENDING` | 172.89ms |
| `POST /transactions/130/email/verify` | 200 | `130` | `PROCEED` · `EMAIL_OTP_VERIFIED` | `VERIFIED` | 55.91ms |

v1이 계산한 위험 점수는 **78.2081605점**으로 추가 인증 구간인 71점 이상 81점 미만에 해당했습니다. 로컬 테스트 메일함의 인증번호를 확인한 뒤 같은 거래 `#130`이 진행됐습니다. 시간은 시연 호스트에서 파드 포트 포워딩을 거쳐 각 API 응답을 받을 때까지의 단일 측정값입니다. [인증 전후 API 응답](backend-real-model-otp-2026-12-22.json) · [기존 동일 점수의 이중화 검증](backend-failover.md#검증-결과)

관리자 거래 상세 `/admin/transactions/130`의 API 응답에서도 거래 `#130`, 서빙 v1, 위험 점수 `78.2081605`, 결제 `PROCEED`와 인증 `VERIFIED`가 일치했습니다.

최종 시연을 재현할 때는 `amount`, `currency`, `features`가 모두 포함된 요청 파일을 실제 모델 결제 API에 사용합니다. 화면 캡처는 한 거래의 **추가 인증 요청 → 인증 성공 후 같은 ID로 진행** 두 상태를 기록합니다.
