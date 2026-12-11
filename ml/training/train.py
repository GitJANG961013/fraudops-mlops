"""최초 학습: 기획안 후보 LR · DT · RF + LightGBM(추가 제안) + PyTorch MLP(교보재 비교) → 검증셋 비교 → MLflow 등록."""
import json
import time

import lightgbm as lgb
import mlflow
import numpy as np
import pandas as pd
from mlflow.models import infer_signature
from sklearn.ensemble import RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from config import (ARTIFACT_DIR, EXPERIMENT_NAME, GOLD_DIR, MLFLOW_TRACKING_URI, REGISTERED_MODEL_NAME,
                     REVIEW_THRESHOLD, SEED, SPLITS)
from training.evaluate import metrics, pick_threshold
from training.torch_model import TorchMLPClassifier


def load(name):
    df = pd.read_parquet(GOLD_DIR / f"{name}.parquet")
    y = df.pop("isFraud").astype(int).values
    df.pop("TransactionID")
    return df, y


def candidates(pos_weight: float) -> dict:
    return {
        "logistic_regression": make_pipeline(
            SimpleImputer(strategy="median"), StandardScaler(),
            LogisticRegression(class_weight="balanced", max_iter=300, random_state=SEED)),
        "decision_tree": make_pipeline(
            SimpleImputer(strategy="median"),
            DecisionTreeClassifier(max_depth=10, min_samples_leaf=100, class_weight="balanced", random_state=SEED)),
        "random_forest": RandomForestClassifier(
            n_estimators=200, max_depth=16, min_samples_leaf=20, max_samples=0.5,
            class_weight="balanced_subsample", n_jobs=-1, random_state=SEED),
        "lightgbm": lgb.LGBMClassifier(
            n_estimators=800, learning_rate=0.05, num_leaves=127, max_depth=-1,
            subsample=0.8, subsample_freq=1, colsample_bytree=0.5, min_child_samples=50,
            scale_pos_weight=pos_weight, random_state=SEED, n_jobs=-1, verbose=-1),
        "pytorch_mlp": TorchMLPClassifier(hidden=(256, 128), dropout=0.2, lr=1e-3, epochs=8,
                                          batch_size=2048, pos_weight=pos_weight, seed=SEED),
    }


def main():
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT_NAME)
    Xtr, ytr = load("train")
    Xva, yva = load("valid")
    pos_weight = float((ytr == 0).sum() / (ytr == 1).sum())
    print(f"train {Xtr.shape} fraud {ytr.mean():.4f} / valid {Xva.shape} fraud {yva.mean():.4f} / scale_pos_weight {pos_weight:.1f}")

    results = {}
    preds = pd.DataFrame({"y": yva})
    for name, model in candidates(pos_weight).items():
        with mlflow.start_run(run_name=name) as run:
            t0 = time.time()
            model.fit(Xtr, ytr)
            p = model.predict_proba(Xva)[:, 1]
            thr = pick_threshold(yva, p)
            m = metrics(yva, p, thr)
            m["fit_seconds"] = round(time.time() - t0, 1)
            mlflow.log_params({"model": name, "n_features": Xtr.shape[1], "scale_pos_weight": round(pos_weight, 2),
                               **{f"split_{k}": f"{a}-{b}" for k, (a, b) in SPLITS.items()}})
            mlflow.log_metrics({f"valid_{k}": v for k, v in m.items()})
            mlflow.log_artifact(str(ARTIFACT_DIR / "feature_list.json"))
            results[name] = {"metrics": m, "run_id": run.info.run_id, "model": model}
            preds[name] = p
            print(f"[{name}] " + " ".join(f"{k}={v:.4f}" for k, v in m.items()))

    best = max(results, key=lambda k: results[k]["metrics"]["pr_auc"])  # 1차 기준: PR-AUC
    bm = results[best]
    print(f"\n선정: {best} (valid PR-AUC {bm['metrics']['pr_auc']:.4f})")

    meta = {
        "model_name": REGISTERED_MODEL_NAME, "algorithm": best,
        "threshold_block": bm["metrics"]["threshold"], "threshold_review": REVIEW_THRESHOLD,
        "valid_metrics": bm["metrics"], "splits": SPLITS,
        "feature_list": "feature_list.json", "fixed_validation_set": "valid (day 102-130)",
    }
    json.dump(meta, open(ARTIFACT_DIR / "meta.json", "w"), ensure_ascii=False, indent=2)
    comp = pd.DataFrame({k: v["metrics"] for k, v in results.items()}).T
    comp.to_csv(ARTIFACT_DIR / "model_comparison.csv")
    preds.to_parquet(ARTIFACT_DIR / "valid_predictions.parquet", index=False)

    with mlflow.start_run(run_id=bm["run_id"]):
        sig = infer_signature(Xva.head(200), bm["model"].predict_proba(Xva.head(200))[:, 1])
        if best == "lightgbm":
            info = mlflow.lightgbm.log_model(bm["model"], name="model", signature=sig,
                                             registered_model_name=REGISTERED_MODEL_NAME)
        else:
            info = mlflow.sklearn.log_model(bm["model"], name="model", signature=sig,
                                            registered_model_name=REGISTERED_MODEL_NAME)
        mlflow.log_artifact(str(ARTIFACT_DIR / "meta.json"))
        mlflow.log_artifact(str(ARTIFACT_DIR / "model_comparison.csv"))
    client = mlflow.MlflowClient()
    version = info.registered_model_version
    client.set_registered_model_alias(REGISTERED_MODEL_NAME, "champion", version)
    print(f"MLflow 등록: {REGISTERED_MODEL_NAME} v{version} @champion")
    meta["model_version"] = str(version)
    json.dump(meta, open(ARTIFACT_DIR / "meta.json", "w"), ensure_ascii=False, indent=2)
    print(comp.round(4).to_string())


if __name__ == "__main__":
    main()
