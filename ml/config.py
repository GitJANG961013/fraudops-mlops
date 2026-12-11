"""경로·분할·기준값을 한 곳에서 관리한다. 팀 합의로 바뀌면 여기만 고친다."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent  # ml/
RAW_DIR = Path(os.getenv("RAW_DIR", ROOT / "data" / "raw"))      # Kaggle CSV 위치
BRONZE_DIR = ROOT / "data" / "bronze"
SILVER_DIR = ROOT / "data" / "silver"
GOLD_DIR = ROOT / "data" / "gold"
ARTIFACT_DIR = ROOT / "artifacts"

MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", f"sqlite:///{ROOT / 'mlflow.db'}")
EXPERIMENT_NAME = "fraudops-initial-training"
REGISTERED_MODEL_NAME = "fraud-model"

SEED = 42
DAY = 24 * 60 * 60  # TransactionDT 는 초 단위

# 기획안 60/15/15/10 을 거래 수 기준으로 일차에 환산 (실측: 60.3/15.1/14.7/9.9 %)
SPLITS = {             # 이름: (시작일, 끝일) 포함 구간, day = TransactionDT // 86400
    "train": (1, 101),
    "valid": (102, 130),   # 모델 비교·임계값. 재학습 비교에도 고정 사용
    "sim": (131, 161),     # 02 운영 시뮬레이션. isFraud 숨긴 채 리플레이
    "final": (162, 182),   # 최종 테스트. 학습·튜닝 금지
}

# 실측 결측률 99% 초과 칸 → Silver 에서 제거
DROP_COLS = ["id_07", "id_08", "id_21", "id_22", "id_23", "id_24", "id_25", "id_26", "id_27"]

# 임계값: valid 에서 Recall >= 이 값을 지키며 Precision 최대
MIN_RECALL = 0.70
# 판정 단계 (인터페이스 정의서와 동일. block 은 학습 후 임계값으로 대체)
REVIEW_THRESHOLD = 0.30

# 03 재학습 승인 기준 (신경호님과 합의 후 확정)
RETRAIN_MIN_NEW_LABELS = 10_000
RETRAIN_MIN_NEW_FRAUD = 300
APPROVE_MIN_PR_AUC_GAIN = 0.005
APPROVE_MIN_RECALL = 0.70
APPROVE_MAX_PRECISION_DROP = 0.02

LABEL_MATURITY_DAYS = 120  # isFraud 확정까지 최대 기간
