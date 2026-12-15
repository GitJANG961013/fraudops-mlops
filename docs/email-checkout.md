# 결제 이메일 인증 연동

FraudOps 데모 결제는 위험 점수 71점 이상 81점 미만에서 거래를 보류하고 등록된 시연 계정 이메일에 6자리 코드를 보냅니다. 코드가 맞으면 **같은 거래 ID**가 `PROCEED`로 바뀝니다. 패스키 연동은 후속 보안 과제입니다.

## 프론트 화면 연결

프론트 개발 프록시 기준 경로입니다. FastAPI에 직접 요청할 때는 `/api`를 뺍니다.

| 동작 | API | 화면 처리 |
| --- | --- | --- |
| 결제 요청 | `POST /api/transactions` | `AUTH_REQUIRED`와 `authentication.method=EMAIL_OTP`이면 `authentication.email_hint`와 **인증번호 보내기** 표시. 새 결제마다 `Idempotency-Key` 사용 |
| 코드 발송 | `POST /api/transactions/{id}/email/send` | 본문 없이 호출. 응답의 `challenge_id`, `expires_at` 기준으로 입력창과 남은 시간 표시. 같은 요청을 반복하면 기존 코드를 사용 |
| 코드 확인 | `POST /api/transactions/{id}/email/verify` | 최신 `challenge_id`와 `code`를 JSON으로 제출. 코드는 앞자리 `0`을 보존하는 문자열이며, `PROCEED`에서 결제 진행 |
| 만료 후 재발송 | `POST /api/transactions/{id}/email/retry` | `AUTH_RETRY_AVAILABLE`에서 본문 없이 호출. 응답의 새 `challenge_id`와 `expires_at`으로 교체하고 입력값 초기화 |
| 상태 복구 | `GET /api/transactions/{id}` | 새로고침 또는 타이머 종료 후 상태 재조회. `BLOCKED`면 차단 화면으로 전환 |

```json
{
  "challenge_id": "8e3e71217e9c4441ac44cac6b5b05cc88",
  "code": "012345"
}
```

- 최초 인증 제한은 결제 보류 시점부터 3분입니다. 첫 만료 후 3분 이내 한 번 재발송할 수 있고, 새 코드의 기한은 첫 만료 시점에서 3분을 넘지 않습니다. 정확한 기한은 `expires_at`을 사용합니다.
- 코드가 틀리면 HTTP `422`의 `detail.code=INVALID_EMAIL_OTP`와 `detail.attempts_remaining`을 표시합니다. 회차당 다섯 번째 오입력 또는 최종 만료는 `BLOCKED`입니다.
- HTTP `409`에서 거래 상태를 다시 조회합니다. 발송 API가 `503`을 반환하면 메일 발송 오류를 표시하고 기한 내에 다시 시도할 수 있게 합니다.

## 백엔드 테스트 서버 설정

MySQL 환경은 [013 마이그레이션](../database/013_email_payment_codes.sql)을 적용하고 백엔드 DB 계정에 `email_payment_codes`의 조회·추가·수정 권한을 부여합니다. `passkey_transactions`는 기존 거래 소유권 테이블이며 이메일 시연 계정 연결에도 조회·추가 권한이 필요합니다. `frontend_demo`의 임시 SQLite는 시작할 때 스키마를 구성합니다.

| 서버 환경 변수 | 값 |
| --- | --- |
| `FRAUDOPS_AUTH_METHOD` | `EMAIL_OTP` |
| `FRAUDOPS_EMAIL_DEMO_ADDRESS` | 팀이 준비한 시연 계정 메일 주소 |
| `FRAUDOPS_EMAIL_DEMO_TOKEN` | 시연 계정용 무작위 토큰. 32자 이상이며 공백 없이 설정 |
| `FRAUDOPS_SMTP_HOST`, `FRAUDOPS_SMTP_PORT` | SMTP 서버와 암시적 TLS 포트. 기본 포트는 `465` |
| `FRAUDOPS_SMTP_FROM`, `FRAUDOPS_SMTP_USER`, `FRAUDOPS_SMTP_PASSWORD` | 발신 주소와 SMTP 자격 증명 |

결제 프록시는 승인된 시연 사용자에게만 열고, FastAPI 요청에 기존 `X-API-Key`와 `Authorization: Bearer <FRAUDOPS_EMAIL_DEMO_TOKEN>`을 서버에서 넣습니다. 토큰과 SMTP 자격 증명은 서버 환경에만 둡니다. 이 설정은 수신 주소 하나에 연결된 시연 계정용입니다.

모의 점수 환경에서 `amount=75`로 `AUTH_REQUIRED → VERIFIED/PROCEED`를 같은 ID에서 확인하고, `amount=81`은 즉시 `BLOCKED`인지 확인합니다. `PASS_MOCK`은 기존 화면 검증 환경에서 선택할 수 있습니다.
