"""최종 테스트 구간(162~182일)은 마지막 보고에만 사용. champion 성능을 한 번 기록한다."""
import json

import mlflow
import pandas as pd

from config import ARTIFACT_DIR, MLFLOW_TRACKING_URI, REGISTERED_MODEL_NAME
from training.evaluate import metrics
from training.train import load


def main():
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    meta = json.load(open(ARTIFACT_DIR / "meta.json"))
    native = mlflow.lightgbm.load_model(f"models:/{REGISTERED_MODEL_NAME}@champion") if meta["algorithm"] == "lightgbm" \
        else mlflow.sklearn.load_model(f"models:/{REGISTERED_MODEL_NAME}@champion")
    out = {}
    for split in ["valid", "sim", "final"]:
        X, y = load(split)
        p = native.predict_proba(X)[:, 1]
        out[split] = metrics(y, p, meta["threshold_block"])
    df = pd.DataFrame(out).T
    df.to_csv(ARTIFACT_DIR / "champion_by_split.csv")
    print(df.round(4).to_string())


if __name__ == "__main__":
    main()
