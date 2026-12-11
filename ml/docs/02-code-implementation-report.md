# 코드 구현 결과서 · ml/ 01 최초 학습

작성: 서정길 (데이터 파이프라인·ML) · 2026-12-11 · 저장소 `fraudops-mlops/ml/` (main)

**한 줄 요약**: Kaggle CSV를 메달리온(Bronze → Silver → Gold)으로 정리하고, 후보 5종을 같은 검증셋에서 비교해 LightGBM을 `fraud-model` v1(@champion)으로 MLflow에 등록했다. 코드 13개 파일, 627줄.

![전체 흐름](img/00.png)

---

## 1. 모듈 구성

![모듈 구성](img/01.png)

| 파일 | 줄 | 역할 | 다른 파트 연결 |
|---|---|---|---|
| `config.py` | 42 | 경로·분할·임계값·재학습 기준을 한 곳에서 관리 | 팀 합의 값은 여기만 수정 |
| `run_all.py` | 10 | bronze → silver → gold → train → visualize 순서 실행 | Airflow DAG 태스크로 쪼개기 쉬움 |
| `preprocessing/bronze.py` | 27 | CSV → parquet, 원본 값 그대로 + 적재 메타 2칸 | |
| `preprocessing/silver.py` | 58 | 병합·이름 통일·결측 칸 제거·시간 칸·label_status | |
| `preprocessing/features.py` | 72 | 공용 피처 변환 `FeatureBuilder` | FastAPI 서빙, 03 재학습 |
| `preprocessing/gold.py` | 35 | 시간순 4구간 분할 + 피처 저장 | |
| `training/evaluate.py` | 47 | 지표·임계값·재학습 실행 조건·승인 기준 | 03 재학습이 import |
| `training/torch_model.py` | 65 | PyTorch MLP를 sklearn 형태로 감쌈 | |
| `training/train.py` | 111 | 후보 5종 학습·비교 → MLflow 등록 | MLflow Registry |
| `training/visualize.py` | 132 | 그림 6종 + `metrics.json` | 관리자 대시보드 |
| `training/final_report.py` | 28 | champion을 sim·final 구간에서 1회 평가 | 최종 보고 |

데이터(`data/`)와 결과물(`artifacts/`, `mlflow.db`)은 `.gitignore`로 커밋에서 뺐다. 원본 CSV는 읽기만 한다.

---

## 2. 전처리 (메달리온)

**쉬운 설명**: 원재료 창고(Bronze) → 손질한 재료(Silver) → 바로 요리에 쓰는 재료(Gold).

![메달리온 데이터 흐름](img/02.png)

| 단계 | 파일 | 하는 일 | 실행 결과 |
|---|---|---|---|
| Bronze | `bronze.py` | 10만 행씩 나눠 읽어 parquet 저장, `_ingested_at`·`_source_file` 추가 | transaction 590,540행, identity 144,233행 |
| Silver | `silver.py` | LEFT JOIN + `has_identity`, `id-`→`id_`, 99% 결측 9칸 제거, `day/hour/dow`, M1~M9 → 0/1, `label_status` | 590,540행, 사기 3.50%, 신원 있음 24.4% |
| Gold | `gold.py` | `day` 기준 4구간 분할, train에서만 fit 한 변환을 모든 구간에 적용 | 피처 470개 |

```python
# silver.py: 라벨 상태. 운영 데이터는 isFraud 없이 들어오므로 pending
df["label_status"] = np.where(df["isFraud"].notna(), "confirmed", "pending")
```

**분할 결과** (기획안 60/15/15/10을 거래 수 기준으로 일차에 환산)

| 구간 | 일차 | 건수 | 사기 % | 용도 |
|---|---|---|---|---|
| train | 1~101 | 356,216 | 3.38 | 학습 |
| valid | 102~130 | 88,957 | 4.04 | 모델 비교·임계값, 재학습 비교에도 고정 |
| sim | 131~161 | 86,636 | 3.26 | 02 운영 시뮬레이션 |
| final | 162~182 | 58,731 | 3.76 | 최종 테스트 (학습·튜닝 금지) |

---

## 3. 공용 피처 변환 `FeatureBuilder`

**쉬운 설명**: 학습 때 쓴 "변환 규칙표"를 저장해 두고, 서빙·재학습도 같은 표로 바꾼다. 규칙표는 train 구간만 보고 만든다(미래 정보 누출 방지).

![공용 피처 변환](img/03.png)

| 피처 | 내용 |
|---|---|
| 범주 코드 | 문자 칸 → 정수 코드. 처음 보는 값은 -1 |
| 빈도 | 범주·`card1`·`card2`·`addr1` 값의 등장 비율 |
| uid 집계 | `card1 + addr1 + (day − D1)`로 고객을 추정해 금액·C·D·M 칸 평균·표준편차, 거래 수 |
| 금액 | `amt_log`, `amt_cents`(소수점 부분), `amt_to_uid_mean`(고객 평균 대비 금액) |
| 제외 | `day`(절대 시점), `TransactionID`, `uid` 문자열 |

```python
fb = FeatureBuilder().fit(df[df["split"] == "train"])   # train 에서만 학습
X = fb.transform(part)                                  # 모든 구간·서빙 동일 규칙
```

---

## 4. 모델 학습·선정

![후보 비교와 등록](img/04.png)

- 후보: 기획안 LR·DT·RF + LightGBM + PyTorch MLP(강사 요청). 모두 클래스 불균형 보정(`class_weight` 또는 `scale_pos_weight` 28.6).
- 임계값: valid에서 Recall ≥ 0.70을 지키는 값 중 Precision이 가장 높은 값 (`evaluate.pick_threshold`).
- 선정 기준: valid PR-AUC 최고.

| 모델 | PR-AUC | ROC-AUC | Precision | Recall | F1 | 학습(초) |
|---|---|---|---|---|---|---|
| **LightGBM** | **0.666** | 0.929 | 0.418 | 0.700 | 0.524 | 90.6 |
| PyTorch MLP | 0.557 | 0.900 | 0.272 | 0.700 | 0.392 | 22.7 |
| Random Forest | 0.556 | 0.908 | 0.278 | 0.700 | 0.398 | 38.5 |
| Logistic Regression | 0.488 | 0.871 | 0.198 | 0.700 | 0.309 | 71.6 |
| Decision Tree | 0.443 | 0.851 | 0.124 | 0.769 | 0.213 | 37.3 |

![모델 비교](img/01_model_comparison.png)

![PR 곡선](img/02_pr_curve.png)

**champion 혼동행렬 (valid, 임계값 0.185)**: 정상 통과 81,871 · 오차단 3,495 · 사기 놓침 1,077 · 사기 차단 2,514

![혼동행렬](img/03_confusion_matrix.png)

---

## 5. 구간별 성능 (final_report.py)

| 구간 | PR-AUC | Precision | Recall | 해석 |
|---|---|---|---|---|
| train | 0.9998 | 0.698 | 1.000 | 학습 데이터를 거의 외움 (과적합) |
| valid | 0.666 | 0.418 | 0.700 | 선정 기준 |
| sim | 0.525 | 0.340 | 0.607 | 시간이 지나며 하락 |
| final | 0.529 | 0.349 | 0.582 | 최종 테스트 |

![구간별 성능](img/06_metrics_by_split.png)

valid 이후 성능이 떨어지는 것은 사기 패턴이 시간에 따라 바뀌기 때문이다. 이 하락이 03 재학습이 필요한 근거가 된다.

---

## 6. 재학습 연동 함수 (evaluate.py)

**쉬운 설명**: 확정 라벨이 충분히 쌓이면 다시 배우고, 같은 시험지(valid)에서 기존 모델보다 확실히 나을 때만 교체한다.

![재학습 실행·승인 기준](img/05.png)

```python
should_retrain(n_new_confirmed, n_new_fraud)  # 확정 1만건 + 사기 300건 (pending 미포함)
approve(candidate_metrics, champion_metrics)  # PR-AUC +0.005, Recall ≥ 0.70, Precision 하락 ≤ 0.02
```

숫자는 제안값이며 신경호님과 합의 후 `config.py`에서 수정한다. isFraud는 최대 120일 뒤 확정되므로 `pending` 거래는 학습·카운트 모두에서 뺀다.

---

## 7. 결과물과 다른 파트 연결

![결과물과 대시보드 연결](img/06.png)

| 결과물 | 위치 | 쓰는 곳 |
|---|---|---|
| `fraud-model` v1 @champion | MLflow Registry | FastAPI가 `models:/fraud-model@champion` 로드 |
| `feature_builder.pkl`, `feature_list.json` | `ml/artifacts/` | 서빙 입력 변환, 재학습 |
| `meta.json` (차단 임계값 0.185, 분할, 지표) | `ml/artifacts/`, MLflow | 서빙 판정, 재학습 비교 |
| `metrics.json`, `figures/*.png` | `ml/artifacts/`, MLflow | 관리자 대시보드 |
| `model_comparison.csv`, `champion_by_split.csv` | `ml/artifacts/` | 보고서 |

---

## 8. 실행 방법 (Windows)

```bat
cd D:\workspace\fraudops-mlops\ml
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
set RAW_DIR=D:\workspace\mlo-02-p4\ieee-fraud-detection
python run_all.py
python -m training.final_report
mlflow ui --backend-store-uri sqlite:///mlflow.db
```

- 검증 환경: Python 3.13, scikit-learn 1.10, LightGBM 4.7, MLflow 3.18, pandas 3.1, PyTorch 2.15(CPU), 메모리 15GB. 전체 실행 약 10분.
- 메모리 8GB 이상 권장. MLflow 서버를 쓰면 `set MLFLOW_TRACKING_URI=http://127.0.0.1:5000`.

---

## 9. 구현 중 해결한 문제

| 문제 | 원인 | 조치 |
|---|---|---|
| LR 학습 중 문자 칸 오류 | pandas 3에서 문자 칸 타입이 `object`가 아님 | `is_numeric_dtype`으로 범주 칸 판별 |
| 3GB PC에서 CSV 통째 읽기 실패 | 메모리 부족 | 10만 행 단위로 읽기 + float32 변환 |
| test_identity 칸 이름 불일치 | `id-01` (하이픈) | Silver에서 `id_`로 통일 |
| 하이브리드(LGBM+MLP) 시험 | 순위 평균 0.8/0.2 → 0.653 | 단일 LightGBM 유지 |

## 10. 남은 일 · 합의 필요

- **임계값 정리**: 모델 차단 임계값 0.185가 인터페이스 정의서의 REVIEW 0.30보다 낮다. APPROVE/REVIEW/BLOCK 구간을 다시 정해야 한다.
- 재학습 기준 숫자 (신경호님), MySQL 컬럼, 데모 방식 (팀).
- 과적합 완화(트리 수·잎 수 조정), MLflow pyfunc로 전처리+모델 묶기, Dockerfile (MLflow·Airflow·쿠버네티스 연동 대비).
