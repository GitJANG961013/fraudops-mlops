# FraudOps 운영 콘솔

React + TypeScript + Vite. 모의 결제와 관리자 콘솔 화면입니다.

## 작업 내역

| 한 일 | 화면·근거 |
| --- | --- |
| **화면 구현** · 모의 결제(71~80점 이메일 추가 인증, 81점 이상 즉시 차단)와 관리자 콘솔 전체 | `/payment` · `/admin` 대시보드 · 거래 · 고위험 알림 · 재학습 검토 · 모델 관리 |
| **모델 교체** · 재학습 후보가 교체 조건 5개를 통과하면 담당자가 승격을 승인하고, 문제가 생기면 이전 버전으로 복구하는 흐름과 확인 창·이력 화면 | `/admin/models` · [09c1dab](https://github.com/GitJANG961013/fraudops-mlops/commit/09c1dab) |
| **운영 지표** · 성능을 비용으로 바꾼 비교(놓친 사기·정상 차단·추가 인증), 라벨 확정 전 분포 변화와 확정 후 재현율을 나눈 드리프트 지표 | `/admin/errors` · `/admin/drift` |
| **시스템 운영 상태** · 결제 → 판정 → 저장 → 관리자 화면 각 단계가 정상인지 30초마다 확인하고, 화면마다 어떤 API에 연결됐는지 표로 보여줌. 단계별 상태를 모든 화면 하단 리본에 띄워, 담당자가 다른 화면에서 일하면서도 장애를 바로 알아챌 수 있도록 설계 | `/admin/connections` · 하단 리본 |
| **거래 재생** · IEEE-CIS 131~161일차 거래 86,636건을 시간순으로 결제 API에 보냄. 이 구간은 학습(1~101일차)·모델 선택(102~130일차)·최종 테스트(162~182일차)에 쓰지 않는 운영 시뮬레이션 구간이라, 모델이 처음 보는 거래로 운영을 재현할 수 있음. 보낸 거래마다 점수·판정이 저장되어 대시보드 집계, 거래 목록, 고위험 알림이 함께 늘어나고, 승인 경로 응답 시간(p95) 측정의 입력으로도 씀 | `/replay` |
| **연동 시험** · 첫 연동(2026-12-14)부터 요구사항마다 요청·응답·캡처를 남기고 완료 여부를 표로 관리해, 팀이 진행 상황을 언제든 확인할 수 있게 함 | [검증 기록](docs/evaluation/README.md) · [진행 현황표](docs/evaluation/frontend-requirements-status.md) · [b350945](https://github.com/GitJANG961013/fraudops-mlops/commit/b350945) |
| **화면 공유** · 팀원이 설치 없이 최신 화면을 볼 수 있도록 개발 기간 동안 근무 시간에 임시 터널을 열어 공유 | 주소는 매일 바뀌어 팀 디스코드에만 공유 |

## 검증 기록

화면을 실제 백엔드 API에 연결해 확인한 결과입니다. 확인한 것만 완료로 표시했습니다.

| 문서 | 담긴 내용 |
| --- | --- |
| **[검증 기록](docs/evaluation/README.md)** | 단계별 요청·응답과 화면 캡처 46장 (로그인·세션 유지·로그아웃, 결제 ID 일치, 고위험 알림·읽음, 71~80점 이메일 인증, 81점 즉시 차단, 세션 만료) |
| **[진행 현황표](docs/evaluation/frontend-requirements-status.md)** | 요구사항 ID별 완료 여부, 확인 날짜, 다음 담당, 근거 파일 |

## 데이터 엔지니어 관점에서의 프론트 설계

| 원칙 | 화면에서 한 것 | 근거 |
| --- | --- | --- |
| 숫자는 한 곳에서 | 평가 숫자를 `src/backtestResults.ts` 하나로 모으고, 표·혼동행렬·설명 문장을 모두 여기서 계산 | [17fcbe9](https://github.com/GitJANG961013/fraudops-mlops/commit/17fcbe9) · [1bba371](https://github.com/GitJANG961013/fraudops-mlops/commit/1bba371) |
| 실제와 예시를 구분 | 서버 값은 '연결됨', 문서 값은 '예시', 없는 기능은 '미연동', 확인하지 못한 값은 '미확인' | [09c1dab](https://github.com/GitJANG961013/fraudops-mlops/commit/09c1dab) |
| 성능을 비용으로 | 놓친 사기·정상 차단·추가 인증을 비용 가정으로 바꿔 임계값별 예상 비용 비교 | [09c1dab](https://github.com/GitJANG961013/fraudops-mlops/commit/09c1dab) |
| 모델 교체는 운영 흐름으로 | 성능 기준 5개를 충족하면 모델이 자동 승격되도록 설계하고, 담당자 승인·복구 확인 화면과 예시 이력을 구현함. 해당 커밋 시점에는 API 미연동. | [09c1dab](https://github.com/GitJANG961013/fraudops-mlops/commit/09c1dab) |
| 시간 순서 지키기 | 거래일 일차로 구간 표시, 원본 거래를 시간순으로 재생 | [09c1dab](https://github.com/GitJANG961013/fraudops-mlops/commit/09c1dab) |
| 확인한 것만 완료 | 요구사항마다 요청·응답·캡처를 남긴 [진행 현황표](docs/evaluation/frontend-requirements-status.md) | [83a4720](https://github.com/GitJANG961013/fraudops-mlops/commit/83a4720) |

## 현재 상태

- 개발 중에는 팀원이 별도 설치 없이 최신 화면을 확인할 수 있도록 근무 시간에 임시 터널을 열고, 접속 주소를 팀 디스코드에 공유합니다.
- 샘플 모드는 로그인 화면의 ‘샘플 데이터로 둘러보기’에서 명시적으로 시작합니다. 로그인 성공을 흉내 내거나 계정/비밀번호를 비교하지 않습니다. 페이지 새로고침 시 샘플 상태는 초기화됩니다.
- 2026-12-14 팀 LAN 테스트 API(LightGBM v1)와 로그인·세션·대시보드·거래·알림·읽음·로그아웃을 연동해 확인했습니다. 결과: [`frontend/docs/evaluation/`](docs/evaluation/README.md), 진행 현황: [`frontend/docs/evaluation/frontend-requirements-status.md`](docs/evaluation/frontend-requirements-status.md).
- 비밀번호 변경 화면은 백엔드 API가 준비되면 연결합니다(연동 대기). 재학습은 요청 화면을 API에 연결했고, 실제 실행은 서버의 Airflow 설정이 필요합니다. 패스키는 제외하고 이메일 인증으로 확정했습니다.
- 샘플 거래 3건, 고위험 알림 1건. 모두 팀 레포 `ml/serving/examples/`(커밋 9fddb2e)에서 왔습니다. 거래 ID는 요청 파일의 IEEE 원본 TransactionID(3343244, 3350152, 3418703), 점수는 `expected_scores.json`의 기대 확률 x 100, 상태·사유는 `backend/main.py` `choose_action` 규칙, 정책 버전은 `draft-v1-block-81`입니다. 모델 버전은 확인된 값이 없어 '버전 미확인'으로 표시합니다. 실제 API 응답이 아니며, 51~80점 구간(위험 신호·추가 인증)은 실제 샘플이 없어 넣지 않았습니다. 점수는 floor(확률 x 100) 정수로 표시합니다. 날짜 필터는 실제 API 모드에서만 적용됩니다.
- 확정 사기 집계는 모델 차단과 분리했습니다. 금액/생성시각/전체 이력처럼 관리자 API에서 제공하지 않는 항목을 만들어내지 않습니다.
- 화면 오른쪽 아래의 라이트/다크 버튼으로 테마를 선택합니다. 최초 방문은 기기의 색상 설정을 따르고, 선택은 `fraudops-theme`에 저장해 새로고침과 다른 탭에 반영합니다. 저장소가 차단된 환경에서도 현재 페이지에서 전환할 수 있습니다.

## 로컬 실행·빌드

자기 PC에서 직접 실행할 때만 필요합니다.

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

실행한 PC에서 http://localhost:5173 으로 엽니다(루프백 및 포트 고정). 빌드: `npm.cmd run build`.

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

서버는 HttpOnly 세션 쿠키를 발급하고 모든 관리자 경로에서 세션/권한을 검증해야 합니다. 관리자 API(`/api`) 프록시는 키를 붙이거나 인증을 우회하지 않습니다. 결제 API(`/pay`) 프록시는 로컬 개발용 키 주입으로 개발 서버 환경변수의 키를 요청에 붙이며, 키는 브라우저 코드에 넣지 않습니다. 상태 변경 요청의 CSRF 보호 계약(토큰/헤더)은 서버와 확정 후 추가해야 합니다. 현재 프록시는 로컬 개발용입니다.

관리자 데이터 경로는 지침서의 `/admin/dashboard`, `/admin/transactions`, `/admin/alerts`, `/admin/alerts/{alert_id}/read`를 사용합니다. 목록은 `{ items, next_before_id }`, 거래는 `transaction_id, risk_score, status, reason, model_version, policy_version, authentication`을 가정합니다. 실제 Swagger와 대조가 필요합니다.

모의 결제 API 모드는 검증된 features JSON을 직접 입력합니다. 기본 `{}`는 검증된 모델 샘플이 아닙니다. USD만 사용하며 정답·식별 필드를 제거합니다. 네트워크 오류 후 동일 요청은 기존 Idempotency-Key/본문으로 재시도합니다. ‘새 결제 준비’를 누르면 새 요청을 준비합니다. 추가 인증은 이메일 인증번호(EMAIL_OTP)로 진행하며, PASS_MOCK 버튼은 화면 검증용입니다.

## 참고 자료

- [FDS 운영 흐름](https://brunch.co.kr/@b047a588c11b462/49)
- [이엘온소프트 FDS](https://www.elonsoft.co.kr/solution?t=fds)
- [KICC FDS 정의](https://docs.kicc.co.kr/docs/support/glossary/fds/)
- [Stripe Radar](https://stripe.com/radar/transaction-fraud)

참고 자료의 탐지→확인→대응 흐름을 반영했고, 2026-12-14 프론트엔드 업무지침서를 기능 요구사항으로 사용했습니다.
