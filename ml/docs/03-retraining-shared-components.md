# ml 공용 부품 사용 가이드 (재학습용)

작성 서정길 · 2026-12-14 (12-15 갱신: 2후보·select_candidate·meta 규격) · 대상: 신경호 재학습(airflow/)과 그 작업을 돕는 AI 코딩 도구
기준 커밋: `9fddb2e` (main)

> **AI 코딩 도구에게**: 이 문서는 airflow/ 재학습 코드가 ml/ 공용 부품을 **import해서** 쓰도록 바꾸기 위한 규칙서다.
> 1) `ml/` 아래 파일은 수정하지 않는다. 필요한 변경이 있으면 코드를 고치지 말고 "서정길에게 요청할 내용"으로 따로 적는다.
> 2) 전처리 코드를 airflow/로 **복사하지 않는다**. 반드시 import한다.
> 3) 아래 "미정 항목"은 임의로 결정하지 않는다. 기본값으로 구현하고 설정으로 바꿀 수 있게 둔다.

---

## 1. 역할 경계

```mermaid
flowchart LR
  subgraph ML["ml/ (서정길 · 공용 부품, 수정 금지)"]
    S[preprocessing/silver.py<br/>build · clean]
    F[preprocessing/features.py<br/>FeatureBuilder]
    E[training/evaluate.py<br/>policy_metrics · approve · should_retrain]
    C[config.py<br/>SPLITS · POLICY_BANDS · 기준값]
    P[serving/predictor.py<br/>FraudPredictor · v1 점수]
  end
  subgraph AF["airflow/ (신경호 · 재학습 실행)"]
    D[스냅샷 만들기] --> G[Gold 변환] --> T[후보 학습] --> V[v1과 비교] --> R[MLflow 등록 · 알림]
  end
  S -. import .-> D
  F -. import .-> G
  P -. import .-> V
  E -. import .-> V
  C -. import .-> D
```

- **ml/**: 데이터를 어떻게 정리하고(Silver) 어떻게 숫자로 바꾸는지(Gold), 무엇을 "더 좋다"로 볼지(approve)를 정한다. FastAPI 서빙도 같은 부품을 쓴다.
- **airflow/**: 언제, 어떤 데이터로 다시 학습하고 비교하고 등록할지를 정한다.
- 이유: 전처리가 두 벌이 되면 학습 때와 서빙 때 피처가 달라진다(training-serving skew). 이건 MLOps에서 가장 흔한 실패 원인이다. (Google, *Rules of Machine Learning* Rule #29·#32: https://developers.google.com/machine-learning/guides/rules-of-ml)

> **쉽게 말하면**: ml/는 "공용 부품 창고"이고, airflow/는 그 부품으로 "재학습 라인"을 돌린다. 부품을 각자 따로 만들면 나중에 서로 안 맞는다.

---

## 2. import 방법

ml/ 모듈은 `from config import ...`처럼 **ml/ 폴더를 기준으로** import한다. 그래서 저장소 루트가 아니라 **ml/ 폴더 자체**를 `sys.path`에 넣는다.

```python
import os, sys
from pathlib import Path

ML_ROOT = Path(os.environ["FRAUDOPS_ML_SOURCE"]).resolve()   # 예: /opt/fraudops/ml
sys.path.insert(0, str(ML_ROOT))

from config import SPLITS, POLICY_BANDS, LABEL_MATURITY_DAYS, RETRAIN_MIN_NEW_LABELS, RETRAIN_MIN_NEW_FRAUD
from preprocessing.silver import build, clean
from preprocessing.features import FeatureBuilder
from training.evaluate import policy_metrics, approve, approve_checks, select_candidate, should_retrain, pick_threshold, metrics
from training.candidates import make_candidate              # LightGBM·XGBoost 후보 (설정: config.CANDIDATE_PARAMS)
from serving.predictor import FraudPredictor, to_frame
```

- airflow/dags 쪽에 `config.py`, `preprocessing/`, `training/`, `serving/` 같은 **같은 이름의 파일이나 폴더를 만들지 않는다**. 이름이 겹치면 다른 모듈이 import된다.
- `feature_builder.pkl`을 unpickle하려면 위 path 설정이 먼저 있어야 한다. pickle 안에 `preprocessing.features.FeatureBuilder` 경로가 들어 있기 때문이다.
- 기존 `fraudops_retraining_inputs.py export-mysql --ml-source`가 이미 이 방식이다. 데모 경로도 같은 방식으로 맞춘다.

---

## 3. 공용 부품 목록

| 부품 | 위치 | 입력 → 출력 | 재학습에서 쓰는 곳 |
|---|---|---|---|
| `build(tx, ident)` | preprocessing/silver.py | Kaggle 거래·신원 DataFrame → Silver DataFrame (`day`, `hour`, `dow`, `has_identity`, `label_status` 추가) | 데모 경로: 원본 CSV를 Silver로 |
| `clean(df)` | preprocessing/silver.py | 행 단위 정리(id-01→id_01, M칸 T/F→1/0, 이메일 소문자). 여러 번 적용해도 결과가 같음 | DB `model_features` JSON을 Silver로 맞출 때 |
| `FeatureBuilder` | preprocessing/features.py | `fit(train_silver)` → `transform(any_silver)` = Gold(피처 470개, 순서 고정 `feature_names`) | Gold 변환 |
| `policy_metrics(y, p)` | training/evaluate.py | 라벨, 원점수 → AP, 81점+/71점+ 비율·정밀도·재현율, 구간별 건수 | 후보·v1 평가 |
| `approve(cand, champ)` | training/evaluate.py | `policy_metrics` dict 두 개 → (통과 여부, 사유 문자열) | 승격 판단 |
| `should_retrain(n_new, n_fraud)` | training/evaluate.py | 신규 확정 건수, 신규 사기 건수 → bool (기본 1만·300) | 학습 실행 여부 |
| `SPLITS`, `POLICY_BANDS`, `LABEL_MATURITY_DAYS` | config.py | 분할 일차, 51/71/81 경계, 라벨 확정 120일 | 분할·평가 기준 |
| `FraudPredictor.load(version)` | serving/predictor.py | `artifacts/models/<버전>/` + MLflow 모델 → `.score(records)` | v1 기준 점수 계산 |
| `TorchMLPClassifier` | training/torch_model.py | sklearn 형식(`fit`/`predict_proba`)의 PyTorch MLP | 교보재·추가 실험 (12-15부터 운영 후보 아님) |
| `make_candidate(kind, pos_weight)` | training/candidates.py | `"lightgbm"`/`"xgboost"`, 음성/양성 비 → 학습 전 sklearn 형식 모델 | 후보 학습 (설정은 `config.CANDIDATE_PARAMS`) |
| `select_candidate(cands, champ)` | training/evaluate.py | 후보별 {선택 구간 AP, `policy_metrics`} + 운영 모델 `policy_metrics` → 판정 dict | 2후보 중 적용 검토 대상 선택 |
| `approve_checks(cand, champ)` | training/evaluate.py | `approve()`와 같은 조건을 [{name, actual, passed}] 목록으로 | 관리자 화면·이력 기록 |
| `CANDIDATE_MODELS`, `CANDIDATE_PARAMS` | config.py | 운영 후보 2종과 하이퍼파라미터 (튜닝 1위 값) | 후보 학습 |

---

## 4. 재학습 한 번의 순서

```mermaid
flowchart TD
  A[원본/DB 거래] --> B["Silver: build() 또는 clean()"]
  B --> L["라벨 확정 필터<br/>label_available_day ≤ as_of, isFraud ∈ {0,1}"]
  L --> Q{"should_retrain()<br/>신규 확정 1만·사기 300"}
  Q -- 부족 --> SKIP[skipped 기록 후 종료]
  Q -- 충분 --> SP["분할: 학습 / 임계값 선택 / 평가"]
  SP --> FB["Gold: FeatureBuilder.fit(학습 Silver)<br/>→ transform(세 구간)"]
  FB --> TR[후보 학습]
  SP --> V1["v1 점수: FraudPredictor('1')<br/>평가 구간 Silver에 직접"]
  TR --> CP["policy_metrics(후보) vs policy_metrics(v1)<br/>→ approve()"]
  V1 --> CP
  CP -- 통과 --> PK["버전 폴더 패키징 + MLflow 등록 (Staging)"]
  CP -- 불합격 --> NG[결과·사유 기록, v1 유지]
```

### 4-1. Silver 만들기
```python
silver = build(tx_df, identity_df)          # 데모(IEEE-CIS 원본)
# DB 경로: model_features(JSON, Silver 형식) → DataFrame → clean(df)
```

### 4-2. 라벨 확정 필터
- 학습·평가에는 **기준일(as_of)까지 확정된 0/1 라벨만** 쓴다. `pending`은 제외한다.
- 데모에서는 `label_available_day = day + LABEL_MATURITY_DAYS(120)`로 둔다.

### 4-3. Gold 변환 (주의사항 포함)
```python
META = ["label_available_day", "is_new", "split"]       # 우리가 붙인 관리용 칸
fb = FeatureBuilder().fit(train_silver.drop(columns=META, errors="ignore"))
X_train = fb.transform(train_silver.drop(columns=META, errors="ignore"))
X_eval  = fb.transform(eval_silver.drop(columns=META, errors="ignore"))
names   = fb.feature_names                               # 순서 그대로 저장
```
- ⚠️ **fit 전에 관리용 칸을 반드시 뺀다.** FeatureBuilder는 `TransactionID, isFraud, TransactionDT, label_status, split, uid`만 자동으로 제외한다. `label_available_day`, `is_new` 같은 칸이 남아 있으면 **피처로 들어가 버린다** (2026-12-14 합성 데이터로 확인함). 특히 `label_available_day`는 미래 정보라 누수가 된다.
- `fit`은 **학습 구간에서만** 한다. 평가 구간으로 fit하면 빈도·고객 통계가 새어 들어간다.

### 4-4. v1 기준 점수
```python
v1 = FraudPredictor.load("1")                            # v1 전용 feature_builder 를 함께 읽음
p_v1 = v1.score(eval_silver.drop(columns=["isFraud", "label_status", *META], errors="ignore").to_dict("records"))
```
- ⚠️ v1 점수는 **v1의 feature_builder**로 계산해야 한다. 후보용으로 새로 fit한 builder에 v1 모델을 붙이면 점수가 달라진다.
- 확인: `python ml/serving/example_predict.py --version 1` → 샘플 3건 차이 0.

### 4-5. 비교·승인
```python
pm_v1   = policy_metrics(y_eval, p_v1)
pm_cand = policy_metrics(y_eval, p_cand)
ok, reason = approve(pm_cand, pm_v1)
```
- 두 모델은 **같은 TransactionID 집합**으로 평가한다. 건수가 다르면 중단한다.
- 결과에는 거래 ID, 라벨, 두 원점수, 모델·builder 버전, 평가 파일 SHA-256을 남긴다.
- `pick_threshold`/`metrics`(재현율 70% 이진 기준)는 **참고 지표**로만 기록한다.

### 4-6. 패키징 (FastAPI가 그대로 읽는 형식)
버전 폴더 `FRAUDOPS_MODEL_ARTIFACTS/<버전>/`에 아래 5개를 넣는다. `ml/training/package.py`가 기준 구현이다.

| 파일 | 내용 |
|---|---|
| `feature_builder.pkl` | 이번에 fit한 builder (**모델과 한 쌍**) |
| `feature_list.json` | `fb.feature_names` |
| `input_schema.json` | Silver 입력 칸·타입 |
| `meta.json` | `model_name`, `model_version`, `algorithm`, 정책 구간 지표 |
| `samples.json` | 기동 검증 샘플 5건 + 기대 점수 |

- `FraudPredictor.load`는 `algorithm == "lightgbm"`이면 `mlflow.lightgbm`, 아니면 `mlflow.sklearn`으로 모델을 읽는다. 그래서 **PyTorch 후보는 `TorchMLPClassifier`처럼 sklearn 형식으로 감싸서** `mlflow.sklearn.log_model(..., serialization_format="cloudpickle")`로 등록하면 **FastAPI 코드를 바꾸지 않고** 서빙된다.
- 지금의 `preprocessor.joblib + weights.pt` 번들은 서빙 계약과 다르다. 그대로 두면 백엔드에 로더를 새로 만들어야 한다.

### 4-7. 두 후보 학습·판정 (2026-12-15 진행안)

```python
from config import CANDIDATE_MODELS
from training.candidates import make_candidate
from training.evaluate import policy_metrics, select_candidate

pos_weight = (y_train == 0).sum() / (y_train == 1).sum()
cands = {}
for kind in CANDIDATE_MODELS:                       # ("lightgbm", "xgboost"), 같은 X_train·같은 피처
    m = make_candidate(kind, pos_weight).fit(X_train, y_train)   # X_train 은 DataFrame (열 = fb.feature_names)
    cands[kind] = {"selection_ap": float(average_precision_score(y_sel, m.predict_proba(X_sel)[:, 1])),
                   "policy": policy_metrics(y_eval, m.predict_proba(X_eval)[:, 1])}
decision = select_candidate(cands, pm_champion)     # pm_champion: 같은 평가 거래의 운영 모델 policy_metrics
```

- 순서: 선택 구간 AP 내림차순(같으면 `CANDIDATE_MODELS` 순) → 후보마다 `approve()` → 통과한 첫 후보를 제안. 하나도 없으면 운영 모델 유지.
- 선택 구간 = 학습 뒤·평가 앞 구간 (서비스 경로의 `calibration`). 평가 구간 AP로 순위를 매기지 않는다.
- 반환 예 (1위 미달 → 2위 통과):

```json
{"decision": "propose", "selected": "xgboost", "ranking": ["lightgbm", "xgboost"],
 "summary": "1위 lightgbm 미달, 다음 순위 xgboost 승인 통과 → 적용 검토 대상",
 "candidates": {
   "lightgbm": {"rank": 1, "selection_ap": 0.69, "pr_auc": 0.63, "approved": false,
                "reason": "OK PR-AUC +0.005 이상 (실제 +0.0300) / … / NG 81점+ Precision 하락 <= 0.02 (실제 +0.1000) / …",
                "checks": [{"name": "PR-AUC +0.005 이상", "actual": "+0.0300", "passed": true}, "…"]},
   "xgboost":  {"rank": 2, "selection_ap": 0.67, "pr_auc": 0.62, "approved": true, "reason": "…", "checks": ["…"]}},
 "champion_pr_auc": 0.60, "policy_version": "backend-draft-2026-12-11"}
```

- `decision`: `propose` | `keep_champion`. `propose`여도 **운영 교체가 아니라 적용 검토 대상**이다 (담당자 검토 + FastAPI 로드·샘플 점수 확인 후 교체).
- `approve()` 문자열 결과는 기존과 같다 (2000건 무작위 입력으로 이전 코드와 대조).

### 4-8. meta.json 규격 (버전 폴더 `<버전>/meta.json`)

`FraudPredictor.load`가 읽는 칸은 **필수 3개**뿐이다. 나머지는 추적·복구용이며, 없어도 서빙은 동작한다.

| 칸 | 필수 | 예 | 쓰는 곳 |
|---|---|---|---|
| `model_name` | 필수 | `"fraud-model"` | MLflow 등록 이름 |
| `model_version` | 필수 | `"3"` (폴더 이름과 같아야 함) | 로드 시 대조 |
| `algorithm` | 필수 | `"lightgbm"` \| `"xgboost"` | 로더 선택 (lightgbm 외는 sklearn 형식) |
| `created_at` | 권장 | `"2026-12-15T06:30:00Z"` (UTC) | 이력 |
| `params` | 권장 | `config.CANDIDATE_PARAMS[kind]` + `scale_pos_weight`·`random_state` | 재현 |
| `feature_count` | 권장 | `470` | 피처 계약 확인 (`feature_list.json`과 같아야 함) |
| `data` | 권장 | `{"as_of_day": …, "train": [1, 145], "selection": [146, 161], "evaluation": [162, 182], "n_train": …, "n_fraud_train": …}` (거래일, 백테스트 실험 기준) | 학습 범위 |
| `input_sha256` | 권장 | 스냅샷 파일별 SHA-256 dict | 같은 데이터인지 확인 |
| `code_version` | 권장 | `{"git_commit": "0436cfe…"}` | 같은 코드인지 확인 |
| `runs` | 권장 | `{"request_id": …, "airflow_dag_id": …, "airflow_run_id": …, "mlflow_run_id": …}` | 실행 기록 연결 |
| `reference_version` | 권장 | `"1"` | 비교한 운영 모델 |
| `policy_version`, `policy_metrics` | 권장 | `policy_metrics()` 결과 (평가 거래) | 운영 구간 성능 |
| `selection` | 권장 | `select_candidate()` 반환값 전체 | 후보별 AP·승인 여부·사유 |
| `experiment_key` | 선택 | airflow 중복 등록 방지 키 | 재실행 시 같은 버전 재사용 |

- 운영 변경 이력(적용 전후 버전·담당자·시각·사유·복구)은 모델 묶음이 아니라 **백엔드 이력**에 남긴다. 한 묶음은 여러 번 적용·복구될 수 있기 때문이다.
- `samples.json` 허용 오차: `self_check()` 기본값 1e-6.

---

## 5. 하지 말 것

| 금지 | 이유 |
|---|---|
| ml/ 파일 수정, 전처리 복사 | 학습과 서빙 피처가 어긋남 |
| 원본 피처 몇 개만 직접 골라 학습 (현 데모 경로) | v1(Gold 470)과 비교가 안 되고 서빙 계약과도 다름 |
| 평가 구간으로 fit·임계값·튜닝 | 성능이 부풀려짐 |
| 입력에 `isFraud` 포함 | 정답 누수 |
| v1 점수를 새 builder로 계산 | 기준 점수가 틀어짐 |

---

## 6. 미정 항목 (서정길·신경호 합의 전, 설정값으로 둘 것)

| 항목 | 기본값(제안) | 대안 |
|---|---|---|
| feature_builder | 재학습마다 새로 fit, 모델과 한 쌍으로 버전 관리 | v1 builder 재사용 (`fraudops_retraining_inputs.py` 현 방식) |
| 평가 구간 | final 162~182일 (고정 백테스트로 기록) | valid 102~130일 (회귀 확인용) |
| 학습 기간 | 전체 확정 데이터 + 최근 거래 가중치, 사기 거래는 전부 유지 | 최근 N일 창 |
| 승인 함수 | `ml/training/evaluate.py approve()`로 통일 | 이진 Recall 70% 기준 병행 |
| 라이브러리 | ml: pandas 3.1.2 · Python 3.13 / airflow: pandas 2.3.3 · 3.12 → 하나로 맞추기 | v1 pickle은 2.3.3에서 로드·변환 동일 확인됨(12-11) |

---

## 7. 완료 확인 목록 (AI 코딩 도구용)

- [ ] airflow/ 코드에서 전처리를 직접 구현한 부분이 없다 (`build`/`clean`/`FeatureBuilder` import만 사용)
- [ ] Gold 피처 수와 순서가 `fb.feature_names`와 같다
- [ ] fit 입력에 `label_available_day`, `is_new`, `split`이 없다
- [ ] 후보와 v1의 평가 TransactionID 집합이 같다
- [ ] v1 샘플 3건 점수 차이 0 (`example_predict.py --version 1`)
- [ ] 결과에 `policy_metrics` 두 개와 `approve()` 사유 문자열이 남는다
- [ ] 후보 버전 폴더를 `FraudPredictor.load(<버전>)`으로 읽고 `self_check()`가 통과한다
- [ ] `ml/` 아래 변경 파일 0개 (`git status ml/`)

## 출처
- 팀 코드: `ml/preprocessing/*.py`, `ml/training/evaluate.py`, `ml/training/package.py`, `ml/serving/predictor.py` (커밋 9fddb2e)
- 입력 계약: `ml/docs/input-contract.md`
- 재학습 현황: `docs/retraining-candidate.md`, `airflow/dags/fraudops_retraining_*.py`
- Google, Rules of Machine Learning: https://developers.google.com/machine-learning/guides/rules-of-ml
- MLflow Model Registry: https://mlflow.org/docs/latest/ml/model-registry/
