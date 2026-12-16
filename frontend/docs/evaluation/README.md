# 프론트 / 관리자 화면 연동 / LAN 테스트 API · LightGBM v1

무엇을 확인했는지: 팀 LAN 테스트 API(팀 LAN 테스트 서버:8000, LightGBM v1)에 프론트 관리자 화면을 연결해 로그인 → 새로고침 후 세션 유지 → 고위험 알림에서 같은 거래 상세 열기 → 읽음 처리 → 로그아웃 후 접근 차단을 브라우저에서 확인했습니다.
결과가 어땠는지: 0~5단계 모두 기대 결과와 같았습니다. 알림·상세·API 응답의 거래 ID가 모두 3으로 일치했고, 읽음 처리 후 미확인 알림이 1건에서 0건으로 줄었습니다.
그래서 어떤 결정을 했는지: 관리자 인증·조회·읽음 흐름과 결제 → 관리자 화면 거래 ID 일치는 LAN API 기준으로 연동 완료로 봅니다. 모의 환경(75점 추가 인증) 확인은 실행 코드가 저장소에 올라온 뒤 진행합니다.

## 요구사항별 증거 (먼저 보기)

요구 번호로 찾으면 됩니다. 증거 파일을 누르면 바로 열립니다. 전체 요구사항과 막힌 항목은 [요청 상태표](frontend-requirements-status.md), 자세한 요청·응답은 아래 "단계별 결과"의 해당 단계를 보세요.

| 요구 번호 | 내용 | 상태 | 증거 | 단계 |
| --- | --- | --- | --- | --- |
| E01 | 서버 상태 확인 /health/ready | 완료 | [00-health-ready.png](00-health-ready.png) | 0 |
| L01 | 관리자 로그인 후 홈 진입 | 완료 | [02-dashboard-logged-in.png](02-dashboard-logged-in.png), [14-main-e2d76de-refresh-me-200.png](14-main-e2d76de-refresh-me-200.png) | 1, 11 |
| L04 | 새로고침 후 세션 유지 | 완료 | [02-session-me-200.png](02-session-me-200.png), [14-main-e2d76de-refresh-me-200.png](14-main-e2d76de-refresh-me-200.png) | 2, 11 |
| L05 | 로그인 없이 관리자 주소 → 로그인 화면 | 완료 | [15-no-login-detail-redirect-me-401.png](15-no-login-detail-redirect-me-401.png) | 12 |
| L06 | 로그아웃 후 관리자 접근 차단 (204 → 401) | 완료 | [14-main-e2d76de-logout-204.png](14-main-e2d76de-logout-204.png), [14-main-e2d76de-after-logout-me-401.png](14-main-e2d76de-after-logout-me-401.png) | 5, 11 |
| L07 | 로그인 없이 관리자 API 호출 거부 (401) | 완료 | [07-no-session-401.txt](07-no-session-401.txt) | 6 |
| L09 | 세션 만료 후 401 → 로그인 화면 | 완료 | [17-session-expired-alerts-401.png](17-session-expired-alerts-401.png), [17-session-expired-console.png](17-session-expired-console.png) | 14 |
| D03 | 알림 → 같은 거래 상세 (거래 ID·점수 일치) | 완료 | [03-transaction-3-detail.png](03-transaction-3-detail.png), [03-transaction-3-response.png](03-transaction-3-response.png) | 3 |
| D04 | 거래 목록 줄 전체 클릭 → 상세 | 완료 | [10-row-click-fix-transaction-4.png](10-row-click-fix-transaction-4.png) | 프론트 변경 |
| D05 | 읽음 후 미확인 알림 1 → 0 | 완료 | [04-read-response.png](04-read-response.png), [04-dashboard-unread-0.png](04-dashboard-unread-0.png) | 4 |
| D10 | 없는 거래 404 안내 | 일부 (404만) | [15-logged-in-transaction-999999-404.png](15-logged-in-transaction-999999-404.png) | 12 |
| P02 | 결제 → 관리자 화면 같은 거래 ID | 완료 | [08-payment-terminal.png](08-payment-terminal.png), [09-transactions-list-alert5.png](09-transactions-list-alert5.png) | 7 |
| R02 | 재학습 검토 대상: 목록·상세 거래 5, 검토 사유, 확정 여부 | 완료 (조회) | [12-review-only-list.png](12-review-only-list.png), [12-transaction-5-review-panel.png](12-transaction-5-review-panel.png), [12-transaction-5-review-response.png](12-transaction-5-review-response.png) | 8 |
| K03 | 75점 → 이메일 6자리 인증 → 같은 거래 ID 정상 진행 | 완료 (실제 메일 발송) | [18-email-75-auth-required.png](18-email-75-auth-required.png), [18-email-75-expired-resend.png](18-email-75-expired-resend.png), [18-email-75-verified-same-id.png](18-email-75-verified-same-id.png), [18-email-75-mail-received.png](18-email-75-mail-received.png), [18-email-75-verify-payload.png](18-email-75-verify-payload.png) | 15 |
| K05 | 81점 이상 인증 없이 즉시 차단 | 완료 | [18-email-81-blocked.png](18-email-81-blocked.png), [13-payment-81-blocked.png](13-payment-81-blocked.png) | 15, 10 |
| M04 | 모델 전환·복구 조회 시안 | 시안 완료 (조회 화면) | [dashboard-f-model-view.html](../../design-drafts/dashboard-f-model-view.html) | - |

상태: 실행 완료

| 기록 | 값 |
| --- | --- |
| 담당·평가 항목 | 프론트(백선영) · 결제 운영 재현과 대시보드 |
| 실행 시각·시간대 | 2026-12-14 15:00~16:24 / Asia/Seoul |
| 실행 환경·API 주소 | 프론트 Vite 개발 서버 http://localhost:5173 → `/api` 프록시 → http://<팀 LAN 테스트 서버>:8000 (팀 LAN 테스트 인스턴스) |
| 프론트·백엔드 커밋/이미지 | 프론트: 로컬 작업본, 커밋 전 (아래 "프론트 변경" 참고) · 백엔드: 미기록 (백엔드 확인 필요) |
| 운영·후보 모델/전처리·정책 버전 | model_version `1` (fraudops-model-v1) · policy_version `draft-v1-block-81` |
| 평가 데이터 구간·건수·원본 ID | 백엔드가 LAN 인스턴스에 넣어 둔 v1 샘플 3건. 거래 3 = 고위험 샘플(원본 TransactionID 3343244) |
| 테스트 입력·재현 명령 | `$env:FRAUDOPS_API_ORIGIN='http://<팀 LAN 테스트 서버>:8000'; npm run dev` 후 fraudops 로그인. 결제: `send_payment_samples.ps1` (키는 실행 시 입력, 파일에 저장 안 함) |
| 거래 ID / 알림 ID / DAG run ID | transaction_id 3·4·5 / alert_id 3·5 / 해당 없음 |
| 기대 결과 | 인수인계 문서(FraudOps 프론트 연동 인수인계)의 API 기대 결과 표와 연동 검증 순서 |
| 실제 결과·HTTP 상태 | 아래 단계별 표 |
| 원본 응답·로그·캡처·실험 링크 | 이 폴더의 PNG 파일 |
| 판단 근거·남은 작업 | 아래 "남은 작업" |

## 단계별 결과

| 단계 | 요청 | 기대 | 실제 | 캡처 |
| --- | --- | --- | --- | --- |
| 0. 접속 확인 | GET /health/ready | 200 | 200 `{"database":"ready"}` | [00-health-ready.png](00-health-ready.png) |
| 1. 로그인 | POST /api/admin/login | 성공 200, 틀린 자격 증명 401 | 성공 후 대시보드 진입 / 틀린 비밀번호 401 (curl 확인) | [02-dashboard-logged-in.png](02-dashboard-logged-in.png) |
| 2. 세션 확인·새로고침 | GET /api/admin/me | 200 `{"username":"fraudops"}` | 새로고침 후 200, 같은 응답 | [02-session-me-200.png](02-session-me-200.png), [02-session-me-response.png](02-session-me-response.png) |
| 3. 고위험 알림 → 같은 거래 상세 | GET /api/admin/alerts, GET /api/admin/transactions/3 | 알림과 상세의 거래 ID 일치 | alert_id 3 · transaction_id 3 · risk_score 99.9711015 · BLOCKED · HIGH_RISK · model_version "1" · read_at null. 화면 99/100, 차단 | [03-transaction-3-detail.png](03-transaction-3-detail.png), [03-transaction-3-response.png](03-transaction-3-response.png), [03-alerts-response-before-read.png](03-alerts-response-before-read.png) |
| 4. 읽음 처리 | POST /api/admin/alerts/3/read | 미확인 수 감소 | read_at 2026-12-14T07:02:30Z (16:02:30 KST), 미확인 알림 1 → 0, 메뉴 배지 사라짐 | [04-read-done-detail.png](04-read-done-detail.png), [04-read-response.png](04-read-response.png), [04-dashboard-unread-0.png](04-dashboard-unread-0.png) |
| 5. 로그아웃 후 접근 차단 | POST /api/admin/logout, GET /api/admin/me | 204, 이후 401 | 204 No Content, 이후 me 401 Unauthorized, /admin 접근 시 로그인 화면 | [05-logout.png](05-logout.png), [05-logout-204.png](05-logout-204.png), [05-after-logout-me-401.png](05-after-logout-me-401.png) |
| 6. 로그인 없이 관리자 API | GET /api/admin/dashboard, transactions, alerts, transactions/999999 | 401 | 모두 401 "Admin session required" (16:12:45) | [07-no-session-401.txt](07-no-session-401.txt) |
| 7. 결제 → 관리자 화면 일치 | POST /transactions (결제 테스트 키, 정상 원본 3350152·고위험 원본 3343244) | 응답 거래 ID가 목록·알림·상세와 같음 | 결제 응답: 거래 4 PROCEED 0.1119321 / 거래 5 BLOCKED 99.9711015. 목록 #1~#5 표시(1·2·4 정상, 3·5 차단, 모두 v1 / draft-v1-block-81). 알림 alert_id 5 → transaction_id 5, read_at null. 상세 4·5 응답·화면이 결제 응답과 같음 | 08-payment-*.json, [08-payment-terminal.png](08-payment-terminal.png), [09-transactions-list-alert5.png](09-transactions-list-alert5.png), [09-transaction-4-detail-response.png](09-transaction-4-detail-response.png), [09-transaction-5-detail-response.png](09-transaction-5-detail-response.png) |
| 8. 새 패턴 검토 대상 (12-15) | GET /api/admin/transactions?review_only=true, GET /api/admin/transactions/5?include_review=true | 목록과 상세에 같은 거래 ID·검토 이유 | 목록·상세 모두 거래 #5, 검토 이유 `NEW_CATEGORY:id_31=…` → 화면 "처음 보는 브라우저 값 (…)", label_status pending → "미확정", 결제 판정(정상 진행)과 별도 표시 | [12-review-only-list.png](12-review-only-list.png), [12-transaction-5-review-panel.png](12-transaction-5-review-panel.png), [12-transaction-5-review-response.png](12-transaction-5-review-response.png) |
| 9. 75점 모의 결제 → 추가 인증 → 정상 진행 (12-15) | 모의 점수 서버(:8010) POST /transactions `amount: 75`, POST /demo/pass/4/{challenge} `verified`, GET /transactions/4 | 같은 거래 ID가 AUTH_REQUIRED → PROCEED | 거래 #4: 10:44:59 AUTH_REQUIRED · PASS_REQUIRED · PASS_MOCK PENDING → 10:46:16 PROCEED · PASS_VERIFIED · PASS_MOCK VERIFIED | [13-payment-75-auth-required.png](13-payment-75-auth-required.png), [13-payment-75-verified-same-id.png](13-payment-75-verified-same-id.png) |
| 10. 81점 즉시 차단 (12-15) | 모의 점수 서버(:8010) POST /transactions `amount: 81` | 인증 없이 BLOCKED | 거래 #5: BLOCKED · HIGH_RISK · authentication null, 화면 "이 결제는 차단되었습니다" | [13-payment-81-blocked.png](13-payment-81-blocked.png) |
| 11. main e2d76de 서버로 로그인 재확인 (12-15) | GET /api/admin/me, POST /api/admin/logout | 새로고침 후 200, 로그아웃 204, 이후 401 | 새로고침 후 me 200·대시보드 유지 → logout 204 → /admin 입력 시 로그인 화면, me 401 | [14-main-e2d76de-refresh-me-200.png](14-main-e2d76de-refresh-me-200.png), [14-main-e2d76de-logout-204.png](14-main-e2d76de-logout-204.png), [14-main-e2d76de-after-logout-me-401.png](14-main-e2d76de-after-logout-me-401.png) |
| 12. 없는 거래·권한 없는 요청 (12-15) | 로그인 없이 /admin/transactions/999999, 로그인 후 같은 주소, 결제 서버 키 없이 POST /transactions, 키 붙여 GET /transactions/999999 | 로그인 화면 이동, 404 안내, 401, 404 | 로그인 없이: me 401 → 로그인 화면. 로그인 후: 999999?include_review=true 404 → 화면 "요청한 항목 또는 API를 찾을 수 없습니다.". 결제 서버: 키 없이 401, 없는 거래 404 "Transaction or challenge not found" | [15-no-login-detail-redirect-me-401.png](15-no-login-detail-redirect-me-401.png), [15-logged-in-transaction-999999-404.png](15-logged-in-transaction-999999-404.png) |
| 13. 이메일 인증번호 화면 흐름 (12-15, 가짜 서버) | 로컬 가짜 서버로 POST /transactions amount: 75 → /email/send → /email/verify(틀린 번호) → 만료 → /email/retry → /email/verify | 같은 거래 ID로 AUTH_REQUIRED → 틀림 안내 → AUTH_RETRY_AVAILABLE → 2회차 → PROCEED | 거래 #9: 틀린 번호 "남은 기회 4번" → 만료 시 오류 줄 지움, "인증 시간 만료 · 재발송 가능" → 다시 보내기(2회차) → EMAIL_OTP_VERIFIED · 정상 진행. 인증번호 고정·시간 40초로 줄인 가짜 서버이며 실제 메일 발송은 아님 | [16-email-otp-flow-fake-server.gif](16-email-otp-flow-fake-server.gif) (아래 화면 흐름), 원본 [16-email-otp-flow-fake-server.mp4](16-email-otp-flow-fake-server.mp4) |
| 14. 세션 만료 (12-15) | 12:51 로그인 후 화면을 그대로 둠 (대시보드 알림 자동 조회) | 60분 뒤 401, 재로그인 안내, 자동 조회 중단 | 13:51:59 GET /api/admin/alerts 401 (me 401) → /admin/login 이동, "세션이 만료되었거나 로그인 정보가 올바르지 않습니다.", 이후 요청 없음 | [17-session-expired-alerts-401.png](17-session-expired-alerts-401.png), [17-session-expired-console.png](17-session-expired-console.png) |
| 15. 이메일 인증 실제 메일 발송 (12-16) | 팀 LAN 테스트 서버(이메일 인증)가 꺼져 있어, 기욱님 안내대로 main 백엔드(`ecedc7c` 이메일 인증)를 프론트 PC에서 모의 점수로 실행. 메일은 시연용 지메일로 실제 발송. POST /transactions amount: 75 → 3분 만료 → /email/retry → 메일 코드로 /email/verify(요청 본문 code = 메일의 6자리), 이어서 amount: 81 | 75: 같은 거래 ID로 AUTH_REQUIRED → EXPIRED → 재발송(2회차) → PROCEED. 81: BLOCKED, 인증 없음 | 거래 #1: EMAIL_OTP_REQUIRED → EMAIL_OTP_EXPIRED → EMAIL_OTP_RETRY → **EMAIL_OTP_VERIFIED · PROCEED**. 거래 #3: BLOCKED · HIGH_RISK · authentication null. 인증번호는 메일로 받음(메일 주소는 결제 화면 표시 k***@gmail.com과 같게 앞 글자만 표시) | [18-email-75-auth-required.png](18-email-75-auth-required.png), [18-email-75-expired-resend.png](18-email-75-expired-resend.png), [18-email-75-verified-same-id.png](18-email-75-verified-same-id.png), [18-email-81-blocked.png](18-email-81-blocked.png), [18-email-75-mail-received.png](18-email-75-mail-received.png), [18-email-75-verify-payload.png](18-email-75-verify-payload.png) |

13번 이메일 인증번호 화면 흐름 (가짜 서버, 인증번호 고정·시간 40초):

https://github.com/user-attachments/assets/59c9a6db-d468-4062-98f3-b215f62915d3



점수 표시: API 99.9711015 → 화면 99 (내림, 81점 경계 근처에서 반올림하지 않는 규칙과 일치).

## 프론트 변경 (반영됨)

- `frontend/src/main.tsx`: 인증 경로를 백엔드 OpenAPI에 맞춤 (`/admin/auth/login|me|logout` → `/admin/login|me|logout`). 거래 목록 줄 전체 클릭으로 상세 이동 (`10-row-click-fix-transaction-4.png`). 새 패턴 검토 대상 탭·상세 검토 칸.
- `frontend/src/PaymentCheck.tsx`: 결제 판정 흐름 확인 화면 (모의 인증, 이메일 인증번호) 서버에서 새 상태를 받으면 이전 오류 안내를 지움.
- `frontend/src/main.tsx`: 로그인 화면의 "인증 연동 대기" 안내 삭제, API 모드 안내를 "서버 응답 기준으로 표시합니다."로 변경.
- `frontend/vite.config.ts`, `frontend/run-dev.ps1`: 개발 서버가 결제 키·시연 토큰을 서버 쪽에서만 붙임.

## 남은 작업

- 거래 목록 표 가로 잘림 수정 (메뉴 정리 때).
- 비밀번호 변경 화면이 부르는 `/admin/auth/password`는 서버에 없음 (백엔드 API 나오면 연결).
- 이메일 인증번호 실제 메일 확인 (테스트 서버 메일 설정 뒤).
- 참고: 아이디는 대소문자를 구분함 (`fraudops`).
