# FraudOps 운영 콘솔

React + TypeScript + Vite. 관리자 로그인, 대시보드, 거래 목록/상세, 고위험 알림/읽음, 모의 결제 화면을 제공합니다.

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

주소: http://localhost:5173 (루프백 및 포트 고정). 빌드: `npm.cmd run build`.

화면 오른쪽 아래의 라이트/다크 버튼으로 테마를 선택합니다. 최초 방문은 기기의 색상 설정을 따르고, 선택은 `fraudops-theme`에 저장해 새로고침과 다른 탭에 반영합니다. 저장소가 차단된 환경에서도 현재 페이지에서 전환할 수 있습니다.

## 현재 상태

- 샘플 모드는 로그인 화면의 ‘샘플 데이터로 둘러보기’에서 명시적으로 시작합니다. 로그인 성공을 흉내 내거나 계정/비밀번호를 비교하지 않습니다. 페이지 새로고침 시 샘플 상태는 초기화됩니다.
- 2026-12-14 팀 LAN 테스트 API(LightGBM v1)와 로그인·세션·대시보드·거래·알림·읽음·로그아웃을 연동해 확인했습니다. 결과: [`frontend/docs/evaluation/frontend-lan-v1-20261214/`](docs/evaluation/frontend-lan-v1-20261214/README.md), 진행 현황: [`frontend/docs/evaluation/frontend-requirements-status.md`](docs/evaluation/frontend-requirements-status.md).
- 비밀번호 변경·패스키·재학습 화면은 백엔드 API가 준비되면 연결합니다(연동 대기).
- 샘플 거래 3건, 고위험 알림 1건. 모두 팀 레포 `ml/serving/examples/`(커밋 9fddb2e)에서 왔습니다. 거래 ID는 요청 파일의 IEEE 원본 TransactionID(3343244, 3350152, 3418703), 점수는 `expected_scores.json`의 기대 확률 x 100, 상태·사유는 `backend/main.py` `choose_action` 규칙, 정책 버전은 `draft-v1-block-81`입니다. 모델 버전은 확인된 값이 없어 '버전 미확인'으로 표시합니다. 실제 API 응답이 아니며, 51~80점 구간(위험 신호·추가 인증)은 실제 샘플이 없어 넣지 않았습니다. 점수는 floor(확률 x 100) 정수로 표시합니다. 날짜 필터는 실제 API 모드에서만 적용됩니다.
- 확정 사기 집계는 모델 차단과 분리했습니다. 금액/생성시각/전체 이력처럼 관리자 API에서 제공하지 않는 항목을 만들어내지 않습니다.

## API 연결

같은 Origin의 `/api`를 사용하고 Vite가 `/api` 접두사를 제거해 `http://127.0.0.1:8000`으로 전달합니다. 다른 백엔드는 개발 서버 실행 전에 `$env:FRAUDOPS_API_ORIGIN='http://<팀 LAN 테스트 서버>:8000'`로 지정합니다. 이 값은 서버 설정에만 사용합니다. API 키를 브라우저나 VITE 환경 변수에 넣지 마세요.

인증 API는 백엔드 프론트 연동 인수인계(LAN v1) 기준입니다.

| API | 계약 |
| --- | --- |
| POST `/admin/login` | 요청 `{ username, password }`, 성공 200 + HttpOnly 세션 쿠키(1시간), 실패 401 |
| GET `/admin/me` | 세션 유효 시 200 `{ username }`, 없거나 만료 시 401 |
| POST `/admin/logout` | 204, 이후 같은 쿠키로 조회하면 401 |
| 비밀번호 변경 | 백엔드 API 미제공 (화면만 준비, 현재 `/admin/auth/password` 임시 경로) |

개발 서버는 백엔드 Origin 확인을 통과하도록 `changeOrigin: true`로 전달하며, 백엔드는 `localhost:5173`, `127.0.0.1:5173` Origin만 허용합니다.

서버는 HttpOnly 세션 쿠키를 발급하고 모든 관리자 경로에서 세션/권한을 검증해야 합니다. Vite 프록시는 키 주입이나 인증 우회를 제공하지 않습니다. 상태 변경 요청의 CSRF 보호 계약(토큰/헤더)은 서버와 확정 후 추가해야 합니다. 현재 프록시는 로컬 개발용입니다.

관리자 데이터 경로는 지침서의 `/admin/dashboard`, `/admin/transactions`, `/admin/alerts`, `/admin/alerts/{alert_id}/read`를 사용합니다. 목록은 `{ items, next_before_id }`, 거래는 `transaction_id, risk_score, status, reason, model_version, policy_version, authentication`을 가정합니다. 실제 Swagger와 대조가 필요합니다.

모의 결제 API 모드는 검증된 features JSON을 직접 입력합니다. 기본 `{}`는 검증된 모델 샘플이 아닙니다. USD만 사용하며 정답·식별 필드를 제거합니다. 네트워크 오류 후 동일 요청은 기존 Idempotency-Key/본문으로 재시도합니다. ‘새 결제 준비’를 누르면 새 요청을 준비합니다. 패스키/PASS_MOCK 확인 버튼과 실제 등록/검증 흐름은 계약 확인 전 연동 대기입니다.

## 참고 자료

- [FDS 운영 흐름](https://brunch.co.kr/@b047a588c11b462/49)
- [이엘온소프트 FDS](https://www.elonsoft.co.kr/solution?t=fds)
- [KICC FDS 정의](https://docs.kicc.co.kr/docs/support/glossary/fds/)
- [Stripe Radar](https://stripe.com/radar/transaction-fraud)

참고 자료의 탐지→확인→대응 흐름을 반영했고, 2026-12-14 프론트엔드 업무지침서를 기능 요구사항으로 사용했습니다.
