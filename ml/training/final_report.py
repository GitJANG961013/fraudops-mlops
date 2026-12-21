"""최종 테스트 구간(162~182일)은 마지막 보고에만 사용. 이번에 학습한 버전의 성능을 한 번 기록한다."""
import json

import mlflow
import pandas as pd

from config import ARTIFACT_DIR, MLFLOW_TRACKING_URI, REGISTERED_MODEL_NAME
from training.evaluate import metrics, policy_metrics, policy_points
from training.train import load


def main():
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    meta = json.load(open(ARTIFACT_DIR / "meta.json", encoding="utf-8"))
    uri = f"models:/{REGISTERED_MODEL_NAME}/{meta['model_version']}"  # champion 은 다른 버전일 수 있다
    native = mlflow.lightgbm.load_model(uri) if meta["algorithm"] == "lightgbm" else mlflow.sklearn.load_model(uri)
    out, pol = {}, {}
    for split in ["valid", "sim", "final"]:
        X, y = load(split)
        p = native.predict_proba(X)[:, 1]
        out[split] = metrics(y, p, meta["compare_threshold"])
        pm = policy_metrics(y, p)
        pol[split] = {f"{a}_{b}": pm[a][b] for a in ["at_block", "at_step_up"] for b in ["rate", "precision", "recall"]}
    df = pd.DataFrame(out).T
    df.to_csv(ARTIFACT_DIR / "champion_by_split.csv")
    pdf = pd.DataFrame(pol).T
    pdf.to_csv(ARTIFACT_DIR / "champion_policy_by_split.csv")
    print(df.round(4).to_string())
    points = policy_points()
    print(f"\n[서버 정책 구간 기준: at_block = {points['block']}점 이상, at_step_up = {points['step_up_auth']}점 이상]")
    print(pdf.round(4).to_string())


if __name__ == "__main__":
    main()
