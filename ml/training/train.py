"""최초 학습: 기획안 후보 LR · DT · RF + LightGBM(추가 제안) + PyTorch MLP(교보재 비교) → 검증셋 비교 → MLflow 등록.

- 후보 하나가 실패하면 기록하고 나머지로 계속한다. 모두 실패하면 중단한다.
- 데이터·설정·라이브러리가 이전 등록과 같으면 점수를 대조해, 같으면 그 버전을 다시 쓰고 다르면 중단한다.
- champion 별칭은 여기서 바꾸지 않는다. 서빙 묶음 검증이 끝난 뒤 training/package.py 가 정한다.
"""
import hashlib
import json
import time
from importlib.metadata import PackageNotFoundError, version as package_version
from pathlib import Path
from tempfile import TemporaryDirectory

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

from config import (ARTIFACT_DIR, EXPERIMENT_NAME, GOLD_DIR, MLFLOW_ARTIFACT_LOCATION, MLFLOW_TRACKING_URI, POLICY_BANDS, POLICY_VERSION,
                     REGISTERED_MODEL_NAME, SEED, SPLITS)
from training.evaluate import metrics, pick_threshold, policy_metrics

try:  # PyTorch 는 선택 의존성. 없으면 MLP 후보만 건너뛴다 (학습 이미지 기본값: 미포함)
    from training.torch_model import TorchMLPClassifier
except ImportError:
    TorchMLPClassifier = None


TRAINING_KEY_TAG = "fraudops_training_key"
SCORE_TOLERANCE = 1e-5  # 같은 조건으로 다시 학습했을 때 허용하는 검증 점수 차이


def load(name):
    df = pd.read_parquet(GOLD_DIR / f"{name}.parquet")
    y = df.pop("isFraud").astype(int).values
    df.pop("TransactionID")
    return df, y


def candidates(pos_weight: float) -> dict:
    c = {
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
            scale_pos_weight=pos_weight, random_state=SEED, n_jobs=-1, verbose=-1,
            deterministic=True, force_col_wise=True),  # 스레드 수와 무관하게 같은 결과. col_wise 는 메모리를 덜 쓴다
    }
    if TorchMLPClassifier is not None:
        c["pytorch_mlp"] = TorchMLPClassifier(hidden=(256, 128), dropout=0.2, lr=1e-3, epochs=8,
                                              batch_size=2048, pos_weight=pos_weight, seed=SEED)
    else:
        print("[train] torch 미설치 → pytorch_mlp 후보 생략")
    return c


def training_key(name, model, frames) -> str:
    """학습 데이터 내용·후보 설정·라이브러리 버전이 같으면 같은 값."""
    versions = {}
    for package in ("lightgbm", "scikit-learn", "numpy", "pandas"):
        try:
            versions[package] = package_version(package)
        except PackageNotFoundError:
            versions[package] = None
    params = model.get_params() if hasattr(model, "get_params") else vars(model)
    params = {k: v for k, v in params.items() if v is None or isinstance(v, (bool, int, float, str, tuple))}
    digest = hashlib.sha256(json.dumps([name, params, versions], sort_keys=True, default=str).encode())
    for X, y in frames:
        digest.update(json.dumps([[c, str(t)] for c, t in X.dtypes.items()]).encode())
        digest.update(pd.util.hash_pandas_object(X, index=False).to_numpy().tobytes())
        digest.update(np.asarray(y, dtype="int64").tobytes())
    return digest.hexdigest()


def reproduced_version(client, key, name, scores):
    """같은 조건으로 등록한 버전을 찾아 검증 점수를 대조한다. 없으면 None, 점수가 다르면 중단."""
    same = [v for v in client.search_model_versions(f"name = '{REGISTERED_MODEL_NAME}'")
            if v.tags.get(TRAINING_KEY_TAG) == key]
    if not same:
        return None
    prior = max(same, key=lambda v: int(v.version))
    with TemporaryDirectory() as tmp:
        path = client.download_artifacts(prior.run_id, "valid_predictions.parquet", tmp)
        before = pd.read_parquet(Path(path), columns=[name])[name].to_numpy()
    diff = float(np.abs(before - scores).max()) if len(before) == len(scores) else float("inf")
    if not diff <= SCORE_TOLERANCE:
        raise RuntimeError(f"재현 실패: 데이터와 설정이 v{prior.version} 과 같은데 검증 점수가 다름 "
                           f"(최대 차이 {diff:.2e}). 새 버전을 등록하지 않고 중단")
    print(f"[train] v{prior.version} 재현 확인 (최대 차이 {diff:.2e}) → 새로 등록하지 않음")
    return str(prior.version)


def save_meta(meta: dict) -> None:
    with open(ARTIFACT_DIR / "meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


def main():
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    if mlflow.get_experiment_by_name(EXPERIMENT_NAME) is None:
        mlflow.create_experiment(EXPERIMENT_NAME, artifact_location=MLFLOW_ARTIFACT_LOCATION)
    mlflow.set_experiment(EXPERIMENT_NAME)
    Xtr, ytr = load("train")
    Xva, yva = load("valid")
    pos_weight = float((ytr == 0).sum() / (ytr == 1).sum())
    print(f"train {Xtr.shape} fraud {ytr.mean():.4f} / valid {Xva.shape} fraud {yva.mean():.4f} / scale_pos_weight {pos_weight:.1f}")

    results, failed = {}, {}
    preds = pd.DataFrame({"y": yva})
    for name, model in candidates(pos_weight).items():
        try:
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
                pm = policy_metrics(yva, p)  # 서버 정책 구간(51/71/81) 기준 운영 성능
                mlflow.log_metrics({f"valid_policy_{a}_{b}": pm[a][b] for a in ["at_block", "at_step_up"] for b in ["rate", "precision", "recall"]})
                mlflow.log_artifact(str(ARTIFACT_DIR / "feature_list.json"))
                results[name] = {"metrics": m, "policy": pm, "run_id": run.info.run_id, "model": model}
                preds[name] = p
                print(f"[{name}] " + " ".join(f"{k}={v:.4f}" for k, v in m.items()))
        except Exception as e:  # MLflow run 은 FAILED 로 남는다
            failed[name] = type(e).__name__
            print(f"[{name}] 학습 실패, 나머지 후보로 계속: {type(e).__name__}: {e}")
    if not results:
        raise RuntimeError(f"모든 후보 학습 실패: {failed}")

    best = max(results, key=lambda k: results[k]["metrics"]["pr_auc"])  # 1차 기준: PR-AUC
    bm = results[best]
    print(f"\n선정: {best} (valid PR-AUC {bm['metrics']['pr_auc']:.4f})")
    client = mlflow.MlflowClient()
    key = training_key(best, bm["model"], [(Xtr, ytr), (Xva, yva)])
    version = reproduced_version(client, key, best, preds[best].to_numpy())

    meta = {
        "model_name": REGISTERED_MODEL_NAME, "algorithm": best,
        "score_output": "원 확률 0~1. 판정 구간은 서버(백엔드) 정책이 결정",
        "policy_version": POLICY_VERSION, "policy_bands": POLICY_BANDS,
        "valid_policy_metrics": bm["policy"],
        "compare_threshold": bm["metrics"]["threshold"],  # 후보 비교용 (Recall 0.70). 서빙 판정에 쓰지 않음
        "valid_metrics": bm["metrics"], "splits": SPLITS,
        "feature_list": "feature_list.json", "fixed_validation_set": "valid (day 102-130)",
        "training_key": key, "failed_candidates": failed,
    }
    save_meta(meta)
    comp = pd.DataFrame({k: v["metrics"] for k, v in results.items()}).T
    comp.to_csv(ARTIFACT_DIR / "model_comparison.csv")
    preds.to_parquet(ARTIFACT_DIR / "valid_predictions.parquet", index=False)

    if version is None:
        with mlflow.start_run(run_id=bm["run_id"]):
            mlflow.log_artifact(str(ARTIFACT_DIR / "meta.json"))
            mlflow.log_artifact(str(ARTIFACT_DIR / "model_comparison.csv"))
            mlflow.log_artifact(str(ARTIFACT_DIR / "valid_predictions.parquet"))  # 다음 재학습의 재현 대조용
            sig = infer_signature(Xva.head(200), bm["model"].predict_proba(Xva.head(200))[:, 1])
            if best == "lightgbm":
                info = mlflow.lightgbm.log_model(bm["model"], name="model", signature=sig,
                                                 registered_model_name=REGISTERED_MODEL_NAME)
            else:
                info = mlflow.sklearn.log_model(bm["model"], name="model", signature=sig,
                                                serialization_format="cloudpickle",  # MLflow 3 기본 skops 는 Pipeline·Torch 래퍼 저장 실패
                                                registered_model_name=REGISTERED_MODEL_NAME)
        version = str(info.registered_model_version)
        client.set_model_version_tag(REGISTERED_MODEL_NAME, version, TRAINING_KEY_TAG, key)
        print(f"MLflow 등록: {REGISTERED_MODEL_NAME} v{version}")
    meta["model_version"] = version
    save_meta(meta)
    print(comp.round(4).to_string())


if __name__ == "__main__":
    main()
