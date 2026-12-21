# 프론트 / 관리자 화면 연동 / LAN 테스트 API · LightGBM v1

무엇을 확인했는지: 팀 LAN 테스트 API(팀 LAN 테스트 서버:8000, LightGBM v1)에 프론트 관리자 화면을 연결해 로그인 → 새로고침 후 세션 유지 → 고위험 알림에서 같은 거래 상세 열기 → 읽음 처리 → 로그아웃 후 접근 차단을 브라우저에서 확인했습니다.
결과가 어땠는지: 0~5단계 모두 기대 결과와 같았습니다. 알림·상세·API 응답의 거래 ID가 모두 3으로 일치했고, 읽음 처리 후 미확인 알림이 1건에서 0건으로 줄었습니다.
그래서 어떤 결정을 했는지: 관리자 인증·조회·읽음 흐름과 결제 → 관리자 화면 거래 ID 일치는 LAN API 기준으로 연동 완료로 봅니다. 모의 환경(75점 추가 인증) 확인은 실행 코드가 저장소에 올라온 뒤 진행합니다.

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

요구사항 열로 K03·K05 같은 ID를 찾습니다. 전체 요구사항과 막힌 항목은 [요청 상태표](frontend-requirements-status.md)를 보세요. 캡처 링크에 마우스를 올리면 파일 이름이 보입니다. 거래 ID·시각 같은 자세한 값은 캡처에 있습니다.

| 단계 | 요구사항 | 요청 | 결과 | 캡처 |
| --- | --- | --- | --- | --- |
| 0. 접속 확인 | E01 | GET /health/ready | 200, database ready | [응답](00-health-ready.png) |
| 1. 로그인 | L01 | POST /api/admin/login | 성공 → 대시보드, 틀린 비밀번호 401 | [대시보드](02-dashboard-logged-in.png) |
| 2. 세션 유지 | L04 | 새로고침 후 GET /api/admin/me | 200, 같은 사용자 | [200](02-session-me-200.png) · [응답](02-session-me-response.png) |
| 3. 알림 → 같은 거래 상세 | D03 | 알림 → GET /api/admin/transactions/3 | 알림·상세 거래 #3 일치, 99점 차단 | [상세](03-transaction-3-detail.png) · [상세 응답](03-transaction-3-response.png) · [알림 응답](03-alerts-response-before-read.png) |
| 4. 읽음 처리 | D05 | POST /api/admin/alerts/3/read | 미확인 1 → 0, 배지 사라짐 | [상세](04-read-done-detail.png) · [응답](04-read-response.png) · [대시보드](04-dashboard-unread-0.png) |
| 5. 로그아웃 후 차단 | L06 | POST /api/admin/logout | 204 → 이후 me 401 → 로그인 화면 | [로그아웃](05-logout.png) · [204](05-logout-204.png) · [401](05-after-logout-me-401.png) |
| 6. 로그인 없이 관리자 API | L07 | dashboard·transactions·alerts | 모두 401 | [기록](07-no-session-401.txt) |
| 7. 결제 → 관리자 화면 | P02 | POST /transactions (정상·고위험 원본) | 결제 응답 거래 #4·#5 = 목록·알림·상세 | [결제](08-payment-terminal.png) · [목록·알림](09-transactions-list-alert5.png) · [#4 응답](09-transaction-4-detail-response.png) · [#5 응답](09-transaction-5-detail-response.png) |
| 8. 새 패턴 검토 대상 | R02 | review_only 목록 → 상세 | 거래 #5, "처음 보는 브라우저 값", 미확정 | [목록](12-review-only-list.png) · [검토 칸](12-transaction-5-review-panel.png) · [응답](12-transaction-5-review-response.png) |
| 9. 75점 모의 인증 (PASS) | 참고 · 이메일 전 PASS 모의 인증 | 75 결제 → 모의 인증 | 같은 거래 #4 AUTH_REQUIRED → PROCEED | [인증 요청](13-payment-75-auth-required.png) · [진행](13-payment-75-verified-same-id.png) |
| 10. 81점 차단 | K05 | 81 결제 | 인증 없이 BLOCKED | [차단](13-payment-81-blocked.png) |
| 11. main 서버로 로그인 재확인 | L01 · L04 · L06 | 새로고침 → 로그아웃 | me 200 → 204 → 401 | [200](14-main-e2d76de-refresh-me-200.png) · [204](14-main-e2d76de-logout-204.png) · [401](14-main-e2d76de-after-logout-me-401.png) |
| 12. 없는 거래·권한 없음 | L05 · D10 (일부: 404만) | 로그인 없이·로그인 후 거래 999999 | 로그인 화면 이동 / 404 안내 | [로그인 이동](15-no-login-detail-redirect-me-401.png) · [404](15-logged-in-transaction-999999-404.png) |
| 13. 이메일 화면 흐름 (가짜 서버) | 참고 · 가짜 서버 화면 연습 | 75 결제 → 틀린 번호 → 만료 → 재발송 → 확인 | 같은 거래 #9로 PROCEED | [GIF](16-email-otp-flow-fake-server.gif) · [영상](16-email-otp-flow-fake-server.mp4) |
| 14. 세션 만료 | L09 | 60분 그대로 둠 | 401 → 로그인 화면, 자동 조회 멈춤 | [401](17-session-expired-alerts-401.png) · [콘솔](17-session-expired-console.png) |
| 15. 이메일 실제 메일 발송 | K03 · K05 | 75 결제 → 만료 → 재발송 → 메일 번호 입력 / 81 결제 | 같은 거래 #1 PROCEED / 81 BLOCKED | [인증 요청](18-email-75-auth-required.png) · [만료 재발송](18-email-75-expired-resend.png) · [같은 ID 진행](18-email-75-verified-same-id.png) · [받은 메일](18-email-75-mail-received.png) · [요청 본문](18-email-75-verify-payload.png) · [81 차단](18-email-81-blocked.png) |
| 16. 거래 목록 줄 클릭 | D04 | 목록 줄 아무 칸 클릭 | 해당 거래 상세로 이동 | [화면](10-row-click-fix-transaction-4.png) |
| 17. 인증 실패 → 차단 | K03 | 75 결제 → 틀린 번호 5회 / 만료 → 재발송 → 또 만료 (테스트 서버, 메일 대신 번호를 파일로 받음) | 둘 다 BLOCKED (EMAIL_OTP_FAILED / EMAIL_OTP_EXPIRED), 관리자 목록·상세 차단. 고위험 알림은 안 생김 (백엔드 5d6bcbc 전 기준, 18단계에서 바뀜) | [5회 틀림](19-email-75-wrong-5-blocked.png) · [두 번 만료](19-email-75-expired-twice-blocked.png) · [목록](19-admin-list-auth-fail-blocked.png) · [상세 #2](19-admin-transaction-2-expired-blocked.png) |
| 18. 인증 실패 → 알림 | K03 | 백엔드 5d6bcbc 반영 후 75 틀린 번호 5회 / 81 / 75 두 번 만료 → 알림 1건 읽음 (테스트 서버, 메일 대신 번호를 파일로 받음) | 알림 3건: 이메일 인증 실패 2건 노란 딱지(5회 틀림·시간 만료), 81점 1건 빨간 딱지. 고위험 차단 수 1(81점만), 미확인 3 → 읽음 후 2 | [알림 목록](20-alerts-unread-3-otp-yellow.png) · [대시보드](20-dashboard-blocked-1-unread-3.png) · [읽음 후](20-dashboard-after-read-unread-2.png) · [전체 알림](20-alerts-all-after-read.png) |
| 참고. 모델 전환·복구 | M04 (시안, 조회만) | API 없음 | 화면 시안 | [12/15 조회 전용 시안 캡처(예시 데이터)](21-model-view-draft-1215.png) |

13번 이메일 인증번호 화면 흐름 (가짜 서버, 인증번호 고정·시간 40초):

https://github.com/user-attachments/assets/59c9a6db-d468-4062-98f3-b215f62915d3



점수 표시: API 99.9711015 → 화면 99 (내림, 81점 경계 근처에서 반올림하지 않는 규칙과 일치).

## 프론트 변경 (반영됨)

- `frontend/src/main.tsx`: 인증 경로를 백엔드 OpenAPI에 맞춤 (`/admin/auth/login|me|logout` → `/admin/login|me|logout`). 거래 목록 줄 전체 클릭으로 상세 이동 (`10-row-click-fix-transaction-4.png`). 새 패턴 검토 대상 탭·상세 검토 칸.
- `frontend/src/PaymentCheck.tsx`: 결제 판정 흐름 확인 화면 (모의 인증, 이메일 인증번호) 서버에서 새 상태를 받으면 이전 오류 안내를 지움.
- `frontend/src/main.tsx`: 로그인 화면의 "인증 연동 대기" 안내 삭제, API 모드 안내를 "서버 응답 기준으로 표시합니다."로 변경.
- `frontend/vite.config.ts`, `frontend/run-dev.ps1`: 개발 서버가 결제 키·시연 토큰을 서버 쪽에서만 붙임.
- `frontend/src/main.tsx`, `api.ts`, `ops.css`: 고위험 알림·대시보드 미리보기에서 이메일 인증 실패 차단은 노란 딱지와 사유(5회 틀림 / 시간 만료)로, 81점 즉시 차단은 빨간 딱지로 구분. 대시보드 카드 설명에 집계 기준 표기 (`20-alerts-unread-3-otp-yellow.png`).
- `frontend/src/PaymentCheck.tsx`: 81점 차단처럼 인증이 없는 결과는 화면 딱지를 `TEST · 인증 없음`으로 표시 (전에는 `PASS_MOCK`으로 잘못 보임, `18-email-81-blocked.png`).

## 19. 2026-12-21 이메일 인증 재확인

팀 시연 환경의 모의 점수 서버에서 75점 결제와 테스트 메일함을 이용해 확인했다. 거래 #3은 발송 → 인증 성공 후 정상 진행했으며, 거래 ID가 유지됐다. 화면의 개별 응답 시간은 판정 18ms, 발송 115ms, 인증 확인 65ms다. [인증 성공·응답 시간](22-email-otp-latency-20261221.png)

거래 #4는 인증 만료 → 재발송(2회차) → 인증 성공 후 정상 진행했으며, 전 단계에서 거래 ID가 유지됐다. [만료 기록](22-email-otp-expired-20261221.png) · [재발송·인증 성공](22-email-otp-retry-success-20261221.png). 두 이미지 파일은 현재 동일하며 만료와 재발송 성공이 단계별 표에 함께 표시된다.

응답 시간은 각 화면 요청의 단일 측정값이며 p95나 실제 운영 모델 지연이 아니다. 이번 재확인에서는 인증 실패 및 최종 만료는 시험하지 않았다.

## 남은 작업

- 비밀번호 변경 화면이 부르는 `/admin/auth/password`는 서버에 없음 (백엔드 API 나오면 연결).
- 이메일 인증번호 실제 메일 확인: 12-21 팀 시연 환경에서 발송·인증·만료 후 재발송을 재확인했다 (19절).
- 참고: 아이디는 대소문자를 구분함 (`fraudops`).
