# 재학습 작업 요청서 (서정길 → 신경호 · airflow/)

작성 2026-12-14 · 기준 커밋: 이 문서가 들어간 main 커밋

> **AI 코딩 도구에게**
> 1. 먼저 아래 "읽을 파일"을 순서대로 읽는다.
> 2. 작업 범위는 `airflow/`, `tests/`, `docs/`(신경호 담당 문서)다. **`ml/` 아래 파일은 수정하지 않는다.** 필요한 변경은 "서정길에게 요청" 목록으로 남긴다.
> 3. 전처리·평가 코드는 복사하지 말고 `ml/`에서 import한다.
> 4. "합의 필요" 항목은 임의로 확정하지 않는다. 기본값으로 구현하고 설정으로 바꿀 수 있게 둔다.

## 1. 읽을 파일 (순서대로)

| 순서 | 경로 | 내용 |
|---|---|---|
| 1 | `ml/docs/03-retraining-shared-components.md` | ml 공용 부품 사용 규칙 (import 방법, 부품 목록, 재학습 순서, 금지 사항) |
| 2 | `docs/evaluation/02-retrain-model-evidence.md` (+ PDF) | 어떤 모델을 왜 후보로 정했는지, 실험 결과 |
| 3 | `ml/experiments/retrain_evidence/` | 위 결과를 만든 코드. **특히 `run_tune.py`의 학습·평가 흐름을 재학습 DAG의 기준 구현으로 쓴다** |
| 4 | `ml/experiments/retrain_evidence/results/results.json` | 기대 수치 (검증 기준) |
| 5 | `ml/training/evaluate.py` | `policy_metrics`, `approve`, `should_retrain` |
| 6 | `ml/training/package.py`, `ml/serving/predictor.py` | FastAPI가 읽는 버전 폴더 형식 |
| 7 | `docs/evaluation/seo-data-model.md` | 팀장 평가 제출 문서 (서정길 파트), 비교 계획 |

## 2. 요청 작업

### 작업 A. 데모 경로를 메달리온으로 교체 (필수)
- 대상: `airflow/dags/fraudops_retraining_demo.py`
- 지금: zip 원본에서 숫자 피처 6개를 직접 뽑음 → v1(470피처)과 비교 불가
- 변경: `ml/preprocessing/silver.build()` → 라벨 확정 필터 → `FeatureBuilder().fit(학습 구간)` → `transform(세 구간)`
- fit 전에 `label_available_day`, `is_new`, `split` 칸 제거 (03 가이드 4-3)
- 스냅샷에 `feature_builder.pkl`도 함께 저장 (모델과 한 쌍)

### 작업 B. 후보 모델을 LightGBM으로 (필수, 기본값)
```python
lgb.LGBMClassifier(n_estimators=800, learning_rate=0.05, num_leaves=255, min_child_samples=200,
                   colsample_bytree=0.5, subsample=0.8, subsample_freq=1, max_depth=-1,
                   scale_pos_weight=<학습 구간 정상/사기 비율>, random_state=42, n_jobs=-1, verbose=-1)
```
- 근거: 04 결과서. 테스트 AP 0.607, approve 3/3, 막힌 정상 최소.
- 설정으로 바꿀 수 있게: `candidate_model = lightgbm | xgboost | pytorch_mlp`
  - xgboost(2순위): `max_depth=12, min_child_weight=10, colsample_bytree=0.5, subsample=0.8, tree_method="hist"`, 나머지 동일
  - pytorch_mlp: `ml/training/torch_model.TorchMLPClassifier` 사용 (지금의 `preprocessor.joblib + weights.pt` 번들 대신). 04 실험에서는 불합격이므로 기본값으로 쓰지 않음

### 작업 C. v1과 비교·판정을 ml 기준으로 (필수)
- v1 점수: **v1의 feature_builder**로 계산 (`FraudPredictor.load("1")` 또는 v1 묶음의 pkl + MLflow 모델)
- 판정: `ml/training/evaluate.approve(policy_metrics(후보), policy_metrics(v1))`
- `fraudops_retraining_evaluation.py`의 이진 기준(Recall 70%)은 **참고 지표로만** 결과에 남김
- 두 모델의 평가 TransactionID 집합이 다르면 중단

### 작업 D. 통과 시 패키징·등록 (필수)
- 버전 폴더: `feature_builder.pkl`, `feature_list.json`, `input_schema.json`, `meta.json`, `samples.json` (`ml/training/package.py` 형식)
- MLflow: `mlflow.lightgbm.log_model(..., registered_model_name="fraud-model")` → 별칭 **`challenger`**. `champion` 변경은 백엔드(장기욱) 검증 후
- `FraudPredictor.load(<새 버전>).self_check()` 통과 확인

### 작업 E. 평가 증빙 남기기 (팀장 지시, 신경호 파트)
- 라벨 부족으로 건너뛴 실행 1건 + 라벨 충분해서 후보 학습·비교한 실행 1건의 `result.json`, DAG 로그
- 결과를 `docs/evaluation/`에 Markdown으로 (맨 위 세 줄: 무엇을 확인 / 결과 / 결정)

## 3. 기본값과 합의 필요 항목

| 항목 | 기본값 (서정길 제안) | 상태 |
|---|---|---|
| 분할 (백테스트) | 학습 1~145 / 선택 146~161 / 테스트 162~182 | 합의 필요 |
| 라벨 | 확정 0·1만, 데모는 거래일+120일에 확정 | 기존 합의 |
| 학습 실행 조건 | 신규 확정 1만 건 + 사기 300건 (`should_retrain`) | 기존 제안 유지 |
| feature_builder | 재학습마다 새로 fit, 모델과 한 쌍 | 합의 필요 |
| 승인 함수 | `ml/training/evaluate.approve()` 하나로 통일 | 합의 필요 |
| 최근 가중치 | 사용 안 함 (04 실험에서 이득 없음), 옵션으로만 | 제안 |

## 4. 완료 기준 (AI 도구가 스스로 확인)

- [ ] 백테스트 설정(위 분할, 시드 42)으로 LightGBM 후보 테스트 AP가 **0.607 ± 0.005**, v1 테스트 AP가 **0.5287**
- [ ] 같은 실행에서 `approve()` 결과가 통과 (`results.json`의 `lightgbm_tuned` 사유 문자열과 같은 형식)
- [ ] fit 입력에 관리용 칸 없음, 피처 470개·순서 = `fb.feature_names`
- [ ] 새 버전 폴더를 `FraudPredictor.load(<버전>)`으로 읽고 `self_check()` 통과
- [ ] 라벨 부족 시 `skipped_insufficient_labels` 기록, 모델 파일 없음
- [ ] `git status ml/` 변경 0개
- [ ] `tests/`에 위 항목 단위 테스트 추가

## 5. 서정길에게 요청할 것이 생기면
`ml/` 코드 변경이 필요하면 이 표에 추가해서 알려 주세요.

| 요청 | 이유 | 상태 |
|---|---|---|
| (예) FeatureBuilder 관리용 칸 자동 제외 | fit 실수 방지 | 검토 예정 |
