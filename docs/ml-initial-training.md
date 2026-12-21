# ML 파트 · 최초 학습(v1) 실행과 데이터 안내

작성 서정길 · 2026-12-17 · 코드: [`ml/`](../ml/) · 상세 실행: [ml/README.md](../ml/README.md)

> 팀 통합용 요약. 원본 데이터와 학습 결과물은 저장소에 없고, 여기에는 받는 위치와 기준값만 적는다.

## 1. 한 번에 실행하기
```bat
cd ml
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
set RAW_DIR=<원본 CSV 폴더>
python run_all.py
```
`run_all.py` 는 원본 읽기 → Bronze → Silver → Gold → 5개 모델 비교 → MLflow 등록(`fraud-model` v1, @champion) → 서빙 묶음(`artifacts/models/1/`)까지 한 번에 실행한다. CPU 4코어 기준 약 6분, 메모리 8GB 이상. 이미 `champion`이 있으면 바꾸지 않으며, 바꾸려면 `python run_all.py --set-champion`으로 실행한다.

| 확인 항목 | 기대값 |
|---|---|
| Gold train | 356,216건 (day 1~101), 사기 12,039건, 피처 470개 |
| Gold valid / sim / final | 88,957 / 86,636 / 58,731건 |
| LightGBM valid PR-AUC | 0.6663 (ROC-AUC 0.9288). 등록된 v1 기준이며, 다른 PC에서 새로 학습하면 조금 다를 수 있다 (2026-12-21 재실행 0.6659) |
| 샘플 점수 | 저장소 루트에서 `python ml/serving/example_predict.py --version 1` 세 건 차이 0 |

## 2. 데이터 위치 (저장소 밖)
| 파일 | 받는 곳 | 비고 |
|---|---|---|
| `train_transaction.csv`, `train_identity.csv` | Kaggle [IEEE-CIS Fraud Detection](https://www.kaggle.com/competitions/ieee-fraud-detection/data) 또는 팀장님 PC 공유 폴더 | `RAW_DIR` 로 지정. `train_transaction.csv` SHA-256 `3a5c83ab6b3cc13dcabe5ffa9f522307fd5f7f7b6e6f6a60c32284ca6283d642` |

Kaggle 은 대회 규칙 동의 후 `kaggle competitions download -c ieee-fraud-detection` 로 받는다. `test_*.csv` 는 쓰지 않는다.

## 3. v1 학습 데이터와 라벨 기준
| 항목 | 값 |
|---|---|
| 일차 정의 | `day = TransactionDT // 86400` (Kaggle 기준 시각부터 지난 일수) |
| 분할 | train 1~101 · valid 102~130 · sim 131~161 · final 162~182 (`ml/config.py` `SPLITS`) |
| 학습에 쓴 라벨 | train 1~101일, 확정 라벨(`isFraud`)만 356,216건 |
| 라벨 확정 지연 | 120일 (`LABEL_MATURITY_DAYS`) |
| v1 라벨 기준일 | **221일차** = 마지막 학습일 101 + 120. 재학습의 "이전 라벨 기준"으로 사용 |
| UTC 기준 시각 | **미정**. IEEE 일차를 실제 UTC 로 바꾸는 규칙은 백엔드와 합의 전 |

재학습 DAG 의 `FRAUDOPS_NEW_LABELS_AFTER` 는 UTC 시각을 받는다. 일차 ↔ UTC 변환 규칙이 정해지면 221일차를 그 규칙으로 바꿔 설정한다.

## 4. 환경 셋팅
- **Python 3.13** 으로 가상환경을 만들고 `pip install -r ml/requirements.txt` 로 고정 버전을 설치한다 (1절 명령).
- 고정 버전: pandas 3.1.2, numpy 2.5.5, pyarrow 26.0.1, scikit-learn 1.10.0, lightgbm 4.7.0, xgboost-cpu 3.4.1, mlflow 3.18.1.
- `feature_builder.pkl` 은 pickle 이라 pandas 버전이 다르면 백엔드·재학습에서 못 열 수 있다. 다른 버전을 쓰지 않는다.
- 메모리 8GB 이상. PyTorch MLP 후보까지 비교하려면 `ml/requirements-torch.txt` 를 추가 설치한다 (선택).

## 5. 저장소 밖 결과물 (받는 곳)
| 파일 | 내용 | 받는 곳 |
|---|---|---|
| `fraudops-model-v1.zip` (SHA-256 `1c5ed802184d573ff8860a1bb5396199f0b58b382dc0818b2d78228161f7b9d7`) | v1 MLflow DB + 서빙 묶음 `artifacts/models/1/` | 서정길 인계 폴더 → 팀장님 공유 폴더 |
| `ml-handover-v1.md/.pdf` | v1 인계 문서 (run ID `298ae926020949f791d59daf51068a9e`, 체크섬, 샘플 점수) | 같음 |
| Gold 스냅샷 `gold/{train,valid,sim,final}.parquet` + `snapshot_manifest.json` | v1 전처리기로 변환한 학습·평가 데이터 (아래 해시) | 같음. 없으면 1절 실행으로 재생성 |

Gold 스냅샷 (2026-12-17 재생성, v1 `feature_builder.pkl` 로 변환, 새로 fit 한 결과와 동일):

| 파일 | 건수 | 사기 | 크기(bytes) | SHA-256 |
|---|---:|---:|---:|---|
| train.parquet | 356,216 | 12,039 | 61,314,326 | `f76adf1a212cb7f2bfe9782461dcaa438e27ec487c83bca60533547efb44d9d6` |
| valid.parquet | 88,957 | 3,591 | 14,546,797 | `4899e477db0df15caea1480691a60354f4407e65e5b1edd108ff42a4f12bb743` |
| sim.parquet | 86,636 | 2,824 | 13,923,095 | `bdda9f0d68ca624bd2b66a64ede9b61f687f285b0dc615944f817404ea2f18fb` |
| final.parquet | 58,731 | 2,209 | 10,242,123 | `7d8874dab1142dd49989c612b09e0c0aab57a9b92e1f628f9370818e51b503f4` |

각 파일은 `TransactionID` + 피처 470개 + `isFraud` (472칸). parquet 바이트 해시는 pandas·pyarrow 버전에 따라 달라질 수 있으니, 다른 PC 에서 재생성했다면 건수·사기 수로 대조한다.
