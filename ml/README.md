# ml · 01 최초 학습 (담당: 서정길)

IEEE-CIS 데이터를 메달리온(Bronze → Silver → Gold)으로 정리하고, 후보 모델 4개를 같은 검증셋에서 비교해 MLflow에 `fraud-model` v1(@champion)으로 등록한다.

## 구조
```
ml/
├── config.py               경로·분할·임계값·재학습 승인 기준 (팀 합의 값은 여기만 수정)
├── run_all.py              bronze → silver → gold → train 한 번에 실행
├── requirements.txt
├── preprocessing/
│   ├── bronze.py           Kaggle CSV → parquet (원본 그대로 + 적재 메타)
│   ├── silver.py           병합, id- → id_ 통일, 99% 결측 9칸 제거, has_identity, day/hour/dow, label_status
│   ├── features.py         공용 피처 변환 FeatureBuilder (학습·재학습·서빙 공통)
│   └── gold.py             시간순 4구간 분할 + 피처 변환 저장, feature_list.json
├── training/
│   ├── evaluate.py         지표, 임계값 선택, 재학습 실행 조건·승인 기준 (03 재학습이 import)
│   ├── train.py            LR · DT · RF (기획안) + LightGBM 비교 → MLflow 등록
│   ├── visualize.py        지표 그림 6종 + 대시보드용 metrics.json (MLflow에도 기록)
│   └── final_report.py     최종 테스트 구간 성능 1회 기록
├── data/{raw,bronze,silver,gold}/   데이터 (git 제외)
└── artifacts/              feature_list.json, meta.json, model_comparison.csv (git 제외)
```

## 실행 (Windows 기준)
```bat
cd ml
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
set RAW_DIR=D:\workspace\mlo-02-p4\ieee-fraud-detection
python run_all.py
python -m training.final_report
mlflow ui --backend-store-uri sqlite:///mlflow.db
```
- `RAW_DIR` 에 `train_transaction.csv`, `train_identity.csv` 가 있어야 한다 (.csv.gz 도 가능).
- 메모리 8GB 이상 권장.
- MLflow 서버를 쓰면 `set MLFLOW_TRACKING_URI=http://127.0.0.1:5000`.

## 분할 (기획안 60/15/15/10 → 실제 거래 수로 일차 환산)
| 구간 | 일차 | 건수 | 사기 % | 용도 |
|---|---|---|---|---|
| train | 1~101 | 356,216 | 3.38 | 학습 |
| valid | 102~130 | 88,957 | 4.04 | 모델 비교·임계값. 재학습 비교에도 **고정** |
| sim | 131~161 | 86,636 | 3.26 | 02 운영 시뮬레이션 (isFraud 숨기고 리플레이 → 사후 공개) |
| final | 162~182 | 58,731 | 3.76 | 최종 테스트. 학습·튜닝 금지 |

## 03 재학습 연동 (신경호님)
```python
from preprocessing.features import FeatureBuilder          # 같은 전처리
from training.evaluate import should_retrain, approve, metrics, pick_threshold
```
- `should_retrain(n_confirmed, n_fraud)`: 확정(confirmed) 라벨 1만 건 이상 + 사기 300건 이상 (pending 은 세지 않음)
- `approve(candidate, champion)`: 고정 검증셋(valid)에서 PR-AUC +0.005 이상, Recall ≥ 0.70, Precision 하락 ≤ 0.02
- 숫자는 제안값. 합의 후 `config.py` 수정.

## 02 서빙 연동 (장기욱님)
- 모델: `models:/fraud-model@champion`
- 입력 칸 순서: `artifacts/feature_list.json`, 임계값: `artifacts/meta.json`
- 요청 → 피처 변환: `FeatureBuilder.transform()` (pickle: `artifacts/feature_builder.pkl`)
