"""서빙 산출물 묶음 만들기: artifacts/models/<모델 버전>/ + MLflow 의 같은 run 에 serving/ 으로 기록.

백엔드는 FRAUDOPS_MODEL_ARTIFACTS/<모델 버전>/ 을 읽는다.
  feature_builder.pkl   공용 피처 변환 (train 구간에서만 fit)
  feature_list.json     모델 입력 피처 순서
  input_schema.json     Silver 입력 칸 이름·타입 (서빙 입력 계약)
  meta.json             모델 이름·버전·알고리즘·정책 구간 기준 검증 지표
  samples.json          기동 시 검증용 샘플 입력(isFraud 제외)과 기대 점수
"""
import json
import shutil

import mlflow
import pandas as pd

from config import ARTIFACT_DIR, MLFLOW_TRACKING_URI, REGISTERED_MODEL_NAME, SEED, SILVER_DIR, SPLITS
from serving.predictor import FraudPredictor, to_frame

N_SAMPLES = 5


def _records(df: pd.DataFrame) -> list[dict]:
    return [{k: (None if pd.isna(v) else (v.item() if hasattr(v, "item") else v)) for k, v in r.items()}
            for r in df.to_dict(orient="records")]


def main():
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    meta = json.load(open(ARTIFACT_DIR / "meta.json", encoding="utf-8"))
    version = str(meta["model_version"])
    out = ARTIFACT_DIR / "models" / version
    out.mkdir(parents=True, exist_ok=True)
    for f in ["feature_builder.pkl", "feature_list.json", "meta.json"]:
        shutil.copy(ARTIFACT_DIR / f, out / f)

    silver = pd.read_parquet(SILVER_DIR / "train.parquet")
    schema = {c: str(t) for c, t in silver.drop(columns=["isFraud", "label_status"]).dtypes.items()}
    json.dump(schema, open(out / "input_schema.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # 샘플: valid 구간에서 사기 2건 + 정상 3건 (신원 있음/없음 섞음). 입력에서 isFraud 는 뺀다.
    lo, hi = SPLITS["valid"]
    v = silver[(silver["day"] >= lo) & (silver["day"] <= hi)]
    pick = pd.concat([v[v.isFraud == 1].sample(2, random_state=SEED), v[v.isFraud == 0].sample(3, random_state=SEED)])
    inputs = _records(pick.drop(columns=["isFraud", "label_status"]))

    pred = FraudPredictor.load(version, artifacts_root=str(ARTIFACT_DIR / "models"))
    batch = pred.score(inputs)
    samples = [{"input": i, "expected_score": float(s), "isFraud_for_reference": int(y)}
               for i, s, y in zip(inputs, batch, pick["isFraud"])]
    json.dump(samples, open(out / "samples.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    pred.samples = samples
    print("[package] self_check", pred.self_check())

    run_id = mlflow.MlflowClient().get_model_version(meta["model_name"], version).run_id
    with mlflow.start_run(run_id=run_id):
        mlflow.log_artifacts(str(out), artifact_path="serving")
    print(f"[package] {out} (MLflow run {run_id[:8]} serving/)")


if __name__ == "__main__":
    main()
