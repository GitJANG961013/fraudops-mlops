# 프론트 1·4번 비교 결과 인계 · 신경호

무엇을 확인했는지 — 동일 평가 거래의 운영 모델·후보 점수에서 71점 미만 사기 금액과 71·81점 혼동행렬을 계산하도록 보완했습니다.

결과가 어땠는지 — 금액은 Decimal로 합산해 문자열로 반환합니다. 금액 열이 없는 과거 입력은 null과 누락 사유를 반환합니다. 평가 금액이 음수·비유한 값이면 실패 처리합니다.

그래서 어떤 결정을 했는지 — 기존 비교 계약에 필드를 추가합니다. 1번 API의 comparison 전달을 연결하면 4번 금액도 함께 표시할 수 있습니다.

## 장기욱 · 백엔드 전달

변경 함수는 `airflow/dags/fraudops_retraining_team.py compare_policy()`입니다. 기존 AP·정책 건수와 승인 조건을 유지합니다.

단일 후보 결과의 `comparison.reference`와 `comparison.candidate`에 다음 필드가 추가됩니다. 두 후보 그룹은 기존 구조대로 기준 모델이 `comparison.reference`, 후보별 값이 `comparison.candidates[algorithm].policy_counts`에 들어갑니다.

| 필드 | 의미 |
| --- | --- |
| fraud_below_71_amount | 실제 사기 중 정책 점수 71점 미만의 TransactionAmt 합계. 십진 문자열 또는 null |
| amount_status | available 또는 missing_evaluation_amount |
| confusion_matrices.at_71 | 71점 이상을 양성으로 본 tn·fp·fn·tp |
| confusion_matrices.at_81 | 81점 이상을 양성으로 본 tn·fp·fn·tp |

단일 비교 최상위에는 `evaluation_fraud`, `amount_column=TransactionAmt`, `amount_unit=source_transaction_amount`를 기록합니다. 환율·비용 단가는 적용하지 않습니다. 서비스의 혼합 통화 비교는 통화별 스냅샷과 통화 정보가 준비된 뒤 실행합니다.

두 후보 그룹의 comparison 최상위에도 evaluation_rows·evaluation_fraud·amount_column·amount_unit을 전달합니다. 기존 승인 결과와 선택 AP 순위는 공용 함수의 값을 사용합니다.

GET /admin/retraining/requests/{key}에서 이 비교 JSON을 전달할 응답 계약을 정해 주세요. 현재 추천 후보 이름만 전달하는 경로에 기준·후보 지표를 추가해야 합니다. 평가 기간·거래 수·Run ID·모델 버전·실행 환경을 함께 식별하고, 실제 공유 등록 전 후보는 알고리즘·DAG Run ID로 구분해 주세요.

## 백선영 · 프론트 전달

4번 미탐 금액은 1번 comparison 연결과 함께 제공 가능한 필드입니다. null은 데이터 미확인으로 표시하고 0으로 채우지 않습니다. Decimal 문자열은 표시용 숫자로 변환하되 통화 표시에는 별도 확인이 필요합니다.

혼동행렬은 at_71과 at_81 중 사용한 기준을 표시해 주세요. at_71의 양성에는 추가 인증과 즉시 차단이 포함됩니다. 예상 비용은 건당 비용 가정이 별도 확정돼야 표시할 수 있습니다.

기존 backtestResults.ts의 다중 시드 평균과 Airflow 단일 실행 결과는 실행 조건이 다릅니다. 값 교체 시 같은 실행에서 산출한 AP·건수·금액·행렬을 한 묶음으로 사용해 주세요.

## 검증

정책 경계 0.70·0.71·0.80·0.81, 서로 다른 점수 행 순서, 입력 거래 불일치와 중복을 검사합니다. 새 테스트는 0.10 금액 합산, 누락 금액, NaN·Infinity·음수·문자열 오류와 두 임계값 행렬을 확인합니다.

Docker 데몬이 실행 중이지 않아 이번 변경은 로컬 Python 3.12와 scikit-learn 1.7.2로 검증했습니다. 의존성은 저장소 밖 작업 폴더에 설치했으며 팀 requirements를 변경하지 않았습니다. 공용 후보 비교 테스트 5개가 모두 통과했습니다. [테스트 로그](kyeongho-frontend-comparison-tests.txt)

기존 평가 스냅샷 58,731건과 저장된 후보 점수를 사용해 금액·행렬을 재집계했습니다. [집계 결과와 입력 해시](kyeongho-policy-amount-results.json), [재집계 코드](recompute_policy_amounts.py)를 연결합니다. 새 모델 학습은 수행하지 않았습니다.

| 모델 | 71점 미만 사기 금액 합계 · 스냅샷 단위, 표시 반올림 |
| --- | ---: |
| 기존 v1 | 261,764.34 |
| Airflow LightGBM | 257,346.42 |
| Airflow XGBoost | 261,597.02 |

금액은 저장된 Gold TransactionAmt의 정밀도를 따릅니다. 기존 프론트 문서의 원본 금액 집계와 소수점 차이가 있을 수 있습니다. 원본 CSV·DB DECIMAL 기준의 금액이 필요하면 변환 전 금액을 거래 ID로 연결해야 합니다. 이번 결과를 정산 금액으로 사용하지 않습니다.

이번 변경은 지표 계산 코드입니다. 팀 Registry 신규 등록, 실제 결제·인증 상태, API·브라우저 전체 연동은 별도 실행 범위입니다.
