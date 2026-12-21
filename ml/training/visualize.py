"""지표 시각화 + 대시보드용 metrics.json.

결과: artifacts/figures/*.png, artifacts/metrics.json → 이번에 학습한 버전의 MLflow run 에도 기록.
관리자 화면(React)은 metrics.json 을 그대로 읽으면 된다.
"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mlflow
import numpy as np
import pandas as pd
from matplotlib import font_manager
from sklearn.metrics import confusion_matrix, precision_recall_curve

from config import ARTIFACT_DIR, MLFLOW_TRACKING_URI, REGISTERED_MODEL_NAME, SPLITS
from training.evaluate import metrics, policy_metrics
from training.train import load

for f in ["Malgun Gothic", "AppleGothic", "NanumGothic", "Noto Sans CJK KR", "WenQuanYi Zen Hei"]:  # 한글 폰트 (있는 것 사용)
    if any(f in x.name for x in font_manager.fontManager.ttflist):
        plt.rcParams["font.family"] = f
        break
plt.rcParams["axes.unicode_minus"] = False
COLORS = {"logistic_regression": "#8a94a6", "decision_tree": "#c9a227", "random_forest": "#3d8b5a", "lightgbm": "#2f6fdf", "pytorch_mlp": "#d9534f"}
LABEL = {"logistic_regression": "Logistic Regression", "decision_tree": "Decision Tree", "random_forest": "Random Forest", "lightgbm": "LightGBM", "pytorch_mlp": "PyTorch MLP"}


def main():
    fig_dir = ARTIFACT_DIR / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    with open(ARTIFACT_DIR / "meta.json", encoding="utf-8") as f:
        meta = json.load(f)
    comp = pd.read_csv(ARTIFACT_DIR / "model_comparison.csv", index_col=0)
    preds = pd.read_parquet(ARTIFACT_DIR / "valid_predictions.parquet")
    best, thr = meta["algorithm"], meta["compare_threshold"]  # 후보 비교용 임계값 (Recall 0.70)
    y = preds["y"].values

    # 1) 모델별 지표 막대
    cols = ["pr_auc", "roc_auc", "precision", "recall", "f1"]
    ax = comp[cols].T.rename(columns=LABEL).plot.bar(figsize=(9, 4.5), color=[COLORS[m] for m in comp.index], width=0.8)
    ax.set_title("후보 모델 비교 (검증 102~130일, Recall 0.70 기준 임계값)")
    ax.set_ylim(0, 1); ax.set_xticklabels(["PR-AUC", "ROC-AUC", "Precision", "Recall", "F1"], rotation=0)
    ax.grid(axis="y", alpha=.3); ax.legend(fontsize=8)
    plt.tight_layout(); plt.savefig(fig_dir / "01_model_comparison.png", dpi=150); plt.close()

    # 2) PR 곡선
    plt.figure(figsize=(6, 5))
    for m in comp.index:
        pr, rc, _ = precision_recall_curve(y, preds[m])
        plt.plot(rc, pr, color=COLORS[m], lw=2 if m == best else 1.2, label=f"{LABEL[m]} (AP {comp.loc[m, 'pr_auc']:.3f})")
    plt.axhline(y.mean(), ls="--", c="gray", lw=1, label=f"무작위 ({y.mean():.3f})")
    plt.axvline(0.70, ls=":", c="red", lw=1)
    plt.xlabel("Recall (사기 잡은 비율)"); plt.ylabel("Precision (차단 중 진짜 사기)")
    plt.title("PR 곡선 (검증셋)"); plt.legend(fontsize=8); plt.grid(alpha=.3)
    plt.tight_layout(); plt.savefig(fig_dir / "02_pr_curve.png", dpi=150); plt.close()

    # 3) 혼동행렬 (선정 모델)
    cm = confusion_matrix(y, (preds[best] >= thr).astype(int))
    plt.figure(figsize=(5, 4.3))
    plt.imshow(cm, cmap="Blues")
    names = [["TN 정상→통과", "FP 오차단"], ["FN 미탐", "TP 사기→차단"]]
    for i in range(2):
        for j in range(2):
            plt.text(j, i, f"{names[i][j]}\n{cm[i, j]:,}", ha="center", va="center",
                     color="white" if cm[i, j] > cm.max() / 2 else "black")
    plt.xticks([0, 1], ["예측 정상", "예측 사기"]); plt.yticks([0, 1], ["실제 정상", "실제 사기"])
    plt.title(f"혼동행렬 · {LABEL[best]} (임계값 {thr:.3f})")
    plt.tight_layout(); plt.savefig(fig_dir / "03_confusion_matrix.png", dpi=150); plt.close()

    # 4) 점수 분포
    plt.figure(figsize=(7, 4))
    bins = np.linspace(0, 1, 51)
    plt.hist(preds.loc[preds.y == 0, best], bins=bins, alpha=.6, density=True, label="정상", color="#8a94a6")
    plt.hist(preds.loc[preds.y == 1, best], bins=bins, alpha=.6, density=True, label="사기", color="#d9534f")
    plt.axvline(thr, c="black", ls="--", lw=1, label=f"임계값 {thr:.3f}")
    plt.yscale("log"); plt.xlabel("risk_score"); plt.ylabel("밀도 (로그)")
    plt.title(f"위험 점수 분포 · {LABEL[best]}"); plt.legend()
    plt.tight_layout(); plt.savefig(fig_dir / "04_score_distribution.png", dpi=150); plt.close()

    # 5) 피처 중요도 + 6) 구간별 성능 (이번에 학습한 버전. champion 과 다를 수 있다)
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    client = mlflow.MlflowClient()
    trained = client.get_model_version(REGISTERED_MODEL_NAME, str(meta["model_version"]))
    uri = f"models:/{REGISTERED_MODEL_NAME}/{trained.version}"
    model = mlflow.lightgbm.load_model(uri) if best == "lightgbm" else mlflow.sklearn.load_model(uri)
    feats = json.load(open(ARTIFACT_DIR / "feature_list.json"))
    imp = None
    if hasattr(model, "booster_"):
        imp = pd.Series(model.booster_.feature_importance("gain"), index=feats)
    elif hasattr(model, "feature_importances_"):
        imp = pd.Series(model.feature_importances_, index=feats)
    if imp is not None:
        top = (imp / imp.sum()).sort_values().tail(20)
        plt.figure(figsize=(7, 6)); top.plot.barh(color="#2f6fdf")
        plt.title(f"피처 중요도 상위 20 · {LABEL[best]} (gain 비율)"); plt.grid(axis="x", alpha=.3)
        plt.tight_layout(); plt.savefig(fig_dir / "05_feature_importance.png", dpi=150); plt.close()

    by_split, policy_by_split = {}, {}
    for split in ["train", "valid", "sim", "final"]:
        X, ys = load(split)
        ps = model.predict_proba(X)[:, 1]
        by_split[split] = metrics(ys, ps, thr)
        policy_by_split[split] = policy_metrics(ys, ps)
    bs = pd.DataFrame(by_split).T
    ax = bs[["pr_auc", "precision", "recall", "f1"]].plot(marker="o", figsize=(7, 4))
    ax.set_xticks(range(4)); ax.set_xticklabels([f"{k}\n{SPLITS[k][0]}~{SPLITS[k][1]}일" for k in bs.index])
    ax.set_ylim(0, 1.05); ax.grid(alpha=.3); ax.set_title(f"구간별 성능 · {LABEL[best]} (같은 임계값)")
    plt.tight_layout(); plt.savefig(fig_dir / "06_metrics_by_split.png", dpi=150); plt.close()
    bs.to_csv(ARTIFACT_DIR / "champion_by_split.csv")

    # 대시보드용 JSON
    cm_d = {"tn": int(cm[0, 0]), "fp": int(cm[0, 1]), "fn": int(cm[1, 0]), "tp": int(cm[1, 1])}
    out = {
        "model_name": REGISTERED_MODEL_NAME, "model_version": meta.get("model_version"), "alias": "champion" if "champion" in trained.aliases else None,
        "algorithm": best, "compare_threshold": thr,
        "policy_version": meta["policy_version"], "policy_bands": meta["policy_bands"],
        "policy_by_split": policy_by_split,  # 서버 정책 구간(51/71/81) 기준 운영 성능 → 대시보드 기본 표시
        "candidates": comp[cols + ["threshold", "fit_seconds"]].round(4).to_dict(orient="index"),
        "champion_by_split": bs.round(4).to_dict(orient="index"),
        "confusion_matrix_valid": cm_d,
        "top_features": (imp / imp.sum()).sort_values(ascending=False).head(20).round(4).to_dict() if imp is not None else {},
        "splits": SPLITS,
    }
    with open(ARTIFACT_DIR / "metrics.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    with mlflow.start_run(run_id=trained.run_id):
        mlflow.log_artifacts(str(fig_dir), artifact_path="figures")
        mlflow.log_artifact(str(ARTIFACT_DIR / "metrics.json"))
        mlflow.log_metrics({f"{s}_{k}": v for s, d in by_split.items() for k, v in d.items() if k != "threshold"})
    print(bs.round(4).to_string())
    print("figures:", sorted(p.name for p in fig_dir.glob("*.png")))


if __name__ == "__main__":
    main()
