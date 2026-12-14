"""임계값별 비교표·그래프: v1 vs LightGBM 튜닝(시드 42), 테스트 162~182일.
입력: score_tuned.py가 만든 test_scores.parquet / 출력: results/threshold_table.csv, ml/docs/img/04_threshold.png
사용: python threshold_table.py <out_dir_with_test_scores> <repo>
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(sys.argv[1]); REPO = Path(sys.argv[2])
S = pd.read_parquet(OUT / "test_scores.parquet")
y = S.isFraud.values.astype(int); amt = S.TransactionAmt.values
MODELS = {"v1": "v1 (현재 운영)", "lightgbm_tuned_s42": "LightGBM 튜닝 (시드 42)", "random_forest": "랜덤포레스트(mlcamp)"}
TH = [0.10, 0.185, 0.30, 0.40, 0.50, 0.60, 0.71, 0.81, 0.90]
FP_COST = 50.0  # 가정: 정상 결제 1건을 막았을 때 비용($). 팀 미합의 → 예시

def row(name, s, t):
    f = s >= t
    tp = int((f & (y == 1)).sum()); fp = int((f & (y == 0)).sum()); fn = int((~f & (y == 1)).sum())
    miss_amt = float(amt[~f & (y == 1)].sum())
    return dict(모델=MODELS[name], 임계값=t, 걸린건수=int(f.sum()), 걸린비율=f.mean(), 재현율=tp / max(y.sum(), 1),
                정밀도=tp / max(tp + fp, 1), 놓친사기=fn, 놓친금액=miss_amt, 막힌정상=fp,
                예시비용=miss_amt + fp * FP_COST)

rows = [row(m, S[m].values, t) for m in MODELS for t in TH]
df = pd.DataFrame(rows)
(REPO / "ml/experiments/retrain_evidence/results").mkdir(parents=True, exist_ok=True)
df.to_csv(REPO / "ml/experiments/retrain_evidence/results/threshold_table.csv", index=False, encoding="utf-8-sig")

# 재현율 0.70을 맞추는 임계값(각 모델)
rec = []
for m in MODELS:
    s = S[m].values; ss = np.sort(s[y == 1])[::-1]; t = float(ss[int(np.ceil(0.70 * len(ss))) - 1])
    rec.append(row(m, s, t))
pd.DataFrame(rec).to_csv(REPO / "ml/experiments/retrain_evidence/results/threshold_recall70.csv", index=False, encoding="utf-8-sig")

# 그래프
plt.rcParams["font.family"] = ["NanumGothic", "Noto Sans CJK KR", "DejaVu Sans"]
grid = np.linspace(0.02, 0.98, 97)
fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
for m, c in [("v1", "#888888"), ("lightgbm_tuned_s42", "#1f6feb"), ("random_forest", "#e8912d")]:
    s = S[m].values
    r = [((s >= t) & (y == 1)).sum() / y.sum() for t in grid]
    p = [((s >= t) & (y == 1)).sum() / max((s >= t).sum(), 1) for t in grid]
    fp = [((s >= t) & (y == 0)).sum() for t in grid]
    ax[0].plot(grid, r, color=c, label=f"{MODELS[m]} 재현율"); ax[0].plot(grid, p, color=c, ls="--", label=f"{MODELS[m]} 정밀도")
    ax[1].plot(grid, fp, color=c, label=MODELS[m])
for a in ax:
    for t in (0.71, 0.81): a.axvline(t, color="k", lw=0.6, ls=":")
    a.set_xlabel("임계값 (점수/100)")
ax[0].set_title("임계값별 재현율(실선)·정밀도(점선)"); ax[0].legend(fontsize=7)
ax[1].set_title("임계값별 막힌 정상 결제 건수"); ax[1].set_yscale("log"); ax[1].legend(fontsize=8)
fig.suptitle("테스트 162~182일 (58,731건, 사기 2,209건)")
fig.tight_layout(); fig.savefig(REPO / "ml/docs/img/04_threshold.png", dpi=130)
print(df.to_string()); print(pd.DataFrame(rec).to_string())
