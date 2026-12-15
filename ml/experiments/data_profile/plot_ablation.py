"""ablation.json → 확인 실험 그림. 사용: python plot_ablation.py <03-data-profile 폴더>"""
import json, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(sys.argv[1])
raw = open(OUT / "ablation.json", "rb").read()
try:
    r = json.loads(raw.decode("utf-8"))
except UnicodeDecodeError:
    r = json.loads(raw.decode("cp949"))
plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False, "figure.dpi": 130,
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 9})
groups = [
    ("LightGBM (학습 48.5만 건)", [("lgbm_base", "기준: NaN 그대로"), ("lgbm_median", "결측 → 중앙값"), ("lgbm_no_weight", "불균형 가중치 끔"),
                               ("lgbm_dedupV", "중복 V 정리 (171칸만)"), ("lgbm_no_highcard_agg", "빈도·고객 집계 제거")]),
    ("표본 20만 건: 같은 표본 비교", [("lgbm_200k", "LightGBM"), ("lr_mlcamp_300", "LR 기존 (중앙값+표준화)"), ("lr_converged", "LR 수렴까지"),
                                ("lr_log_na", "LR + 부호로그 + 결측표시"), ("lr_binned", "LR + 20분위 구간화"),
                                ("mlp_standard", "MLP 중앙값+표준화"), ("mlp_quantile_na", "MLP 분위변환+결측표시")]),
]
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), gridspec_kw={"width_ratios": [5, 7]})
for ax, (title, items) in zip(axes, groups):
    items = [(k, l) for k, l in items if k in r]
    vals = [r[k]["ap"] for k, _ in items]
    cols = ["#2a6fdb" if k.startswith("lgbm") else "#e8833a" if k.startswith("lr") else "#8e5bd0" for k, _ in items]
    y = range(len(items))[::-1]
    ax.barh(list(y), vals, color=cols)
    for yy, v in zip(y, vals):
        ax.text(v, yy, f" {v:.3f}", va="center")
    ax.set_yticks(list(y), [l for _, l in items]); ax.set_xlim(0, max(vals) * 1.2); ax.set_xlabel("테스트 162~182일 AP")
    ax.set_title(title)
fig.tight_layout(); fig.savefig(OUT / "dp09_ablation.png"); plt.close(fig)
print("saved")
