"""데이터 특성 실측 (모델 선정 근거용). 원본 IEEE-CIS train_transaction + train_identity 를 Silver 규칙으로 합친 뒤 측정한다.

구간은 재학습 근거 실험과 같다: 학습 1~145일 / 선택 146~161일 / 테스트 162~182일.
사용: python profile.py <repo> <raw 폴더> <출력 폴더>
"""
import json, sys, time
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.metrics import roc_auc_score

REPO, RAW, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(REPO / "ml"))
from preprocessing.silver import build

plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False, "figure.dpi": 130,
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})
BLUE, ORANGE, GRAY, RED = "#2a6fdb", "#e8833a", "#9aa0a6", "#d64545"
R = {}
t0 = time.time()


def rd(name):
    p = RAW / name
    return pd.read_csv(p if p.exists() else RAW / (name + ".gz"), low_memory=False)


tx, ident = rd("train_transaction.csv"), rd("train_identity.csv")
raw_cols = list(tx.columns) + [c for c in ident.columns if c != "TransactionID"]
R["raw"] = {"tx_rows": len(tx), "tx_cols": tx.shape[1], "id_rows": len(ident), "id_cols": ident.shape[1]}
s = build(tx, ident); del tx, ident
print("silver", s.shape, round(time.time() - t0), flush=True)
TR, ES, TE = (1, 145), (146, 161), (162, 182)
tr, te = s[s.day.between(*TR)], s[s.day.between(*TE)]
y = s.isFraud.astype(int)
META = {"TransactionID", "isFraud", "TransactionDT", "label_status", "day", "hour", "dow", "has_identity"}
feat = [c for c in s.columns if c not in META]
num = [c for c in feat if pd.api.types.is_numeric_dtype(s[c])]
cat = [c for c in feat if c not in num]
R["silver"] = {"rows": len(s), "cols": s.shape[1], "n_feat_raw": len(feat), "n_numeric": len(num), "n_categorical": len(cat),
               "categorical_cols": cat}

# ---------------- 1. 클래스 불균형 ----------------
R["imbalance"] = {"fraud": int(y.sum()), "normal": int((y == 0).sum()), "fraud_rate": float(y.mean()),
                  "ratio_normal_per_fraud": float((y == 0).sum() / y.sum())}
wk = s.groupby(s.day // 7).isFraud.agg(["mean", "size"])
R["imbalance"]["weekly_fraud_rate_min_max"] = [float(wk["mean"].min()), float(wk["mean"].max())]
fig, ax = plt.subplots(1, 2, figsize=(10, 3.2), gridspec_kw={"width_ratios": [1, 2.4]})
ax[0].bar(["정상", "사기"], [(y == 0).sum(), y.sum()], color=[GRAY, RED])
for i, v in enumerate([(y == 0).sum(), y.sum()]):
    ax[0].text(i, v, f"{v:,}\n({v / len(y):.1%})", ha="center", va="bottom", fontsize=9)
ax[0].set_ylim(0, len(y) * 1.15); ax[0].set_title("정상 : 사기 = %.0f : 1" % R["imbalance"]["ratio_normal_per_fraud"])
ax[1].plot(wk.index * 7, wk["mean"] * 100, color=RED, marker="o", ms=3)
ax[1].axvspan(*TR, color=BLUE, alpha=.06); ax[1].axvspan(*ES, color=ORANGE, alpha=.1); ax[1].axvspan(*TE, color=RED, alpha=.08)
ax[1].text(70, wk["mean"].max() * 100, "학습 1~145", ha="center", color=BLUE)
ax[1].text(153, wk["mean"].max() * 100, "선택", ha="center", color=ORANGE)
ax[1].text(172, wk["mean"].max() * 100, "테스트", ha="center", color=RED)
ax[1].set_xlabel("거래일"); ax[1].set_ylabel("주별 사기율 %"); ax[1].set_title("주별 사기율")
fig.tight_layout(); fig.savefig(OUT / "dp01_imbalance.png"); plt.close(fig)

# ---------------- 2. 결측 ----------------
miss = s[feat].isna().mean().sort_values(ascending=False)
R["missing"] = {"cells_missing_rate": float(s[feat].isna().values.mean()),
                "n_cols_any_missing": int((miss > 0).sum()), "n_cols_gt50": int((miss > .5).sum()),
                "n_cols_gt90": int((miss > .9).sum()), "n_cols": len(feat),
                "dropped_in_silver_gt99": ["id_07", "id_08", "id_21", "id_22", "id_23", "id_24", "id_25", "id_26", "id_27"]}
# 결측 패턴 묶음: 같은 행에서 함께 비는 칸 (isna 패턴이 완전히 같은 칸끼리)
pat = {}
for c in feat:
    m = s[c].isna().values
    if m.any():
        pat.setdefault(hash(np.packbits(m).tobytes()), []).append(c)
groups = sorted(pat.values(), key=len, reverse=True)
R["missing"]["n_pattern_groups"] = len(groups)
R["missing"]["n_cols_with_missing_in_groups_ge5"] = int(sum(len(g) for g in groups if len(g) >= 5))
R["missing"]["top_groups"] = [{"size": len(g), "rate": float(miss[g[0]]), "head": g[:6]} for g in groups[:8]]
# 결측 자체가 정보인가: 결측일 때 vs 값 있을 때 사기율
rows = []
for c in feat:
    m = s[c].isna()
    if .01 < m.mean() < .99:
        rows.append((c, float(m.mean()), float(y[m].mean()), float(y[~m].mean())))
mi = pd.DataFrame(rows, columns=["col", "miss_rate", "fraud_if_missing", "fraud_if_present"])
mi["ratio"] = mi.fraud_if_present / mi.fraud_if_missing
R["missing"]["informative"] = {"n_cols_checked": len(mi), "n_ratio_ge2_or_le_half": int(((mi.ratio >= 2) | (mi.ratio <= .5)).sum()),
                               "examples": mi.reindex(mi.ratio.sub(1).abs().sort_values(ascending=False).index).head(8).round(4).to_dict("records")}
fig, ax = plt.subplots(1, 2, figsize=(10, 3.4))
ax[0].hist(miss.values * 100, bins=20, color=BLUE)
ax[0].set_xlabel("칸별 결측률 %"); ax[0].set_ylabel("칸 수"); ax[0].set_title(f"결측률 분포 ({len(feat)}칸 중 {R['missing']['n_cols_gt50']}칸이 50% 초과)")
ex = mi.reindex(mi.ratio.sub(1).abs().sort_values(ascending=False).index).head(8).iloc[::-1]
yy = np.arange(len(ex))
ax[1].barh(yy - .2, ex.fraud_if_missing * 100, .4, color=GRAY, label="비었을 때")
ax[1].barh(yy + .2, ex.fraud_if_present * 100, .4, color=RED, label="값 있을 때")
ax[1].set_yticks(yy, ex.col); ax[1].set_xlabel("사기율 %"); ax[1].legend(frameon=False, fontsize=8)
ax[1].set_title("비어 있는지 여부만으로 사기율이 갈린다")
fig.tight_layout(); fig.savefig(OUT / "dp02_missing.png"); plt.close(fig)
# 결측 패턴 그림 (무작위 2,000행 × V 칸)
V = [c for c in feat if c.startswith("V")]
samp = s.sample(2000, random_state=0)
fig, ax = plt.subplots(figsize=(10, 3))
ax.imshow(samp[V].isna().values, aspect="auto", cmap="Greys", interpolation="nearest")
ax.set_xlabel(f"V1 → V339 (검정 = 결측)"); ax.set_ylabel("무작위 2,000건"); ax.set_yticks([])
ax.set_title(f"V 칸은 덩어리째 함께 빈다 (결측 패턴이 완전히 같은 묶음 {R['missing']['n_pattern_groups']}개, 전체 칸 기준)")
fig.tight_layout(); fig.savefig(OUT / "dp03_missing_pattern.png"); plt.close(fig)
print("missing done", round(time.time() - t0), flush=True)

# ---------------- 3. 범주형 · 고카디널리티 ----------------
idlike = cat + ["card1", "card2", "card3", "card5", "addr1", "addr2"]
rows = []
for c in idlike:
    trv = set(tr[c].dropna().unique())
    tev = te[c].dropna()
    rows.append({"col": c, "n_unique": int(s[c].nunique()), "unseen_test_row_rate": float((~tev.isin(trv)).mean()) if len(tev) else 0.0,
                 "top1_share": float(s[c].value_counts(normalize=True).iloc[0]) if s[c].notna().any() else 0.0})
card = pd.DataFrame(rows).sort_values("n_unique", ascending=False)
R["categorical"] = {"table": card.round(4).to_dict("records"), "onehot_dims_total": int(card.n_unique.sum())}
# card1 값별 건수 vs 사기율 (고카디널리티 + 희소)
vc = s.card1.value_counts()
R["categorical"]["card1_values_lt10_rows"] = int((vc < 10).sum())
R["categorical"]["card1_share_rows_in_values_lt10"] = float(vc[vc < 10].sum() / len(s))
fig, ax = plt.subplots(1, 2, figsize=(10, 3.4))
top = card.head(10).iloc[::-1]
ax[0].barh(top.col, top.n_unique, color=BLUE); ax[0].set_xscale("log"); ax[0].set_xlabel("고유값 수 (로그)")
for i, (n, u) in enumerate(zip(top.n_unique, top.unseen_test_row_rate)):
    ax[0].text(n, i, f" {n:,} / 처음 보는 값 {u:.1%}", va="center", fontsize=8)
ax[0].set_title("범주 칸 고유값 수 (테스트에서 처음 보는 값 비율)")
fr = s.groupby("card1").isFraud.agg(["mean", "size"])
ax[1].scatter(fr["size"], fr["mean"] * 100, s=4, alpha=.35, color=BLUE)
ax[1].set_xscale("log"); ax[1].set_xlabel("card1 값별 거래 수 (로그)"); ax[1].set_ylabel("그 값의 사기율 %")
ax[1].set_title(f"card1 {s.card1.nunique():,}개 값: 건수 적을수록 사기율이 튄다")
fig.tight_layout(); fig.savefig(OUT / "dp04_categorical.png"); plt.close(fig)

# ---------------- 4. 수치 분포 · 스케일 ----------------
numc = [c for c in num if s[c].nunique() > 2]
sk = s[numc].skew().dropna()
q = s[numc].quantile([.5, .99, 1.0]).T
q.columns = ["p50", "p99", "max"]
R["numeric"] = {"n_cols": len(numc), "n_abs_skew_gt2": int((sk.abs() > 2).sum()), "n_abs_skew_gt10": int((sk.abs() > 10).sum()),
                "median_abs_skew": float(sk.abs().median()),
                "max_over_p99_gt10_cols": int(((q["max"] / q["p99"].replace(0, np.nan)).abs() > 10).sum()),
                "log10_max_abs_range": [float(np.log10(s[numc].abs().max().replace(0, np.nan)).min()),
                                        float(np.log10(s[numc].abs().max().replace(0, np.nan)).max())],
                "TransactionAmt": {k: float(v) for k, v in s.TransactionAmt.describe(percentiles=[.5, .99]).items()}}
# 비선형(비단조) 측정: 원값 그대로의 AUC vs 학습 구간 20분위 사기율로 바꾼 AUC (테스트 구간)
rows = []
ytr, yte = tr.isFraud.values, te.isFraud.values
for c in numc:
    a, b = tr[c], te[c]
    if a.notna().mean() < .05 or b.nunique() < 3:
        continue
    # 결측 효과와 섞이지 않도록 값이 있는 행만 비교 (결측 정보는 2번에서 따로 측정)
    ka, kb_ = a.notna().values, b.notna().values
    if kb_.sum() < 1000 or len(np.unique(yte[kb_])) < 2:
        continue
    a, b, ya, yb = a[ka], b[kb_], ytr[ka], yte[kb_]
    auc_raw = roc_auc_score(yb, b); auc_raw = max(auc_raw, 1 - auc_raw)
    edges = np.unique(np.quantile(a, np.linspace(0, 1, 21))[1:-1])
    bins_tr = np.digitize(a, edges); bins_te = np.digitize(b, edges)
    rate = pd.Series(ya).groupby(bins_tr).mean()
    pb = pd.Series(bins_te).map(rate).fillna(ya.mean()).values
    auc_bin = roc_auc_score(yb, pb)
    rows.append((c, auc_raw, auc_bin))
nl = pd.DataFrame(rows, columns=["col", "auc_linear", "auc_binned"])
nl["gain"] = nl.auc_binned - nl.auc_linear
R["nonlinear"] = {"n_cols": len(nl), "n_gain_ge_0.05": int((nl.gain >= .05).sum()), "n_gain_ge_0.02": int((nl.gain >= .02).sum()),
                  "median_gain": float(nl.gain.median()), "top": nl.sort_values("gain", ascending=False).head(10).round(4).to_dict("records")}
fig, ax = plt.subplots(1, 3, figsize=(12, 3.4))
ax[0].hist(np.clip(sk.abs(), 0, 60), bins=30, color=BLUE)
ax[0].set_xlabel("|왜도| (60 이상은 60으로)"); ax[0].set_ylabel("칸 수")
ax[0].set_title(f"수치 {len(numc)}칸 중 {R['numeric']['n_abs_skew_gt2']}칸이 |왜도|>2")
bb = pd.qcut(s.TransactionAmt, 20, duplicates="drop")
g = s.groupby(bb, observed=True).isFraud.mean() * 100
ax[1].plot(range(len(g)), g.values, marker="o", color=RED)
ax[1].set_xticks(range(0, len(g), 4), [f"${iv.left:.0f}" for iv in g.index[::4]])
ax[1].set_xlabel("결제 금액 20분위"); ax[1].set_ylabel("사기율 %"); ax[1].set_title("금액이 커질수록 계속 오르지 않는다 (U자)")
ax[2].scatter(nl.auc_linear, nl.auc_binned, s=6, alpha=.5, color=BLUE)
ax[2].plot([.5, .8], [.5, .8], color=GRAY, ls="--")
ax[2].set_xlabel("원값 순서 그대로 AUC"); ax[2].set_ylabel("구간별 사기율로 바꾼 AUC")
ax[2].set_title(f"{R['nonlinear']['n_gain_ge_0.02']}칸이 구간화로 +0.02 이상")
fig.tight_layout(); fig.savefig(OUT / "dp05_numeric.png"); plt.close(fig)
print("numeric done", round(time.time() - t0), flush=True)

# ---------------- 5. 상관 · 중복 (V 칸) ----------------
sv = s[V].sample(100_000, random_state=0)
corr = sv.corr(min_periods=1000).abs()
iu = np.triu_indices(len(V), 1)
vals = corr.values[iu]; vals = vals[~np.isnan(vals)]
# 탐욕 묶음: |r|>0.9 이면 같은 묶음, 묶음당 1칸만 남기면 몇 칸?
keep, used = [], set()
for c in V:
    if c in used:
        continue
    keep.append(c)
    used |= set(corr.index[(corr[c] > .9).values])
R["redundancy"] = {"n_V": len(V), "pairs": int(len(vals)), "share_pairs_abs_r_gt_0.9": float((vals > .9).mean()),
                   "share_pairs_abs_r_gt_0.7": float((vals > .7).mean()),
                   "n_V_after_dedup_0.9": len(keep), "keep_list": keep}
# PCA: 결측을 학습 중앙값으로 채우고 표준화 → 분산 95% 설명 성분 수
from sklearn.decomposition import PCA
Z = sv.fillna(sv.median()); Z = (Z - Z.mean()) / Z.std().replace(0, 1)
ev = np.cumsum(PCA().fit(Z.values).explained_variance_ratio_)
R["redundancy"]["pca_components_for_95pct"] = int(np.searchsorted(ev, .95) + 1)
R["redundancy"]["pca_components_for_99pct"] = int(np.searchsorted(ev, .99) + 1)
fig, ax = plt.subplots(1, 2, figsize=(10, 3.8))
ax[0].imshow(corr.values[:120, :120], cmap="Blues", vmin=0, vmax=1)
ax[0].set_title("V1~V120 |상관계수| (진할수록 같은 정보)"); ax[0].set_xticks([]); ax[0].set_yticks([])
ax[1].plot(np.arange(1, len(ev) + 1), ev * 100, color=BLUE)
ax[1].axhline(95, color=GRAY, ls="--"); ax[1].axvline(R["redundancy"]["pca_components_for_95pct"], color=RED, ls="--")
ax[1].set_xlabel("주성분 수"); ax[1].set_ylabel("누적 설명 분산 %")
ax[1].set_title(f"V {len(V)}칸 → 성분 {R['redundancy']['pca_components_for_95pct']}개로 95%")
fig.tight_layout(); fig.savefig(OUT / "dp06_redundancy.png"); plt.close(fig)
print("redundancy done", round(time.time() - t0), flush=True)

# ---------------- 6. 시간에 따른 분포 이동 ----------------
def psi(a, b, n=10):
    a, b = a.dropna(), b.dropna()
    if len(a) < 100 or len(b) < 100:
        return np.nan
    e = np.unique(np.quantile(a, np.linspace(0, 1, n + 1)))
    if len(e) < 3:
        return np.nan
    e[0], e[-1] = -np.inf, np.inf
    pa = np.histogram(a, e)[0] / len(a) + 1e-4; pb = np.histogram(b, e)[0] / len(b) + 1e-4
    return float(np.sum((pb - pa) * np.log(pb / pa)))
ps = pd.Series({c: psi(tr[c], te[c]) for c in numc}).dropna().sort_values(ascending=False)
R["drift"] = {"psi_n_cols": len(ps), "psi_gt_0.25": int((ps > .25).sum()), "psi_0.1_0.25": int(ps.between(.1, .25).sum()),
              "psi_top": ps.head(10).round(3).to_dict()}
# 시간과 같이 움직이는 칸 (D 계열): 거래일과의 상관
dcols = [c for c in numc if c.startswith("D") and c[1:].isdigit()]
R["drift"]["D_corr_with_day"] = {c: float(s[c].corr(s.day)) for c in dcols}
# 적대적 검증: 학습 1~145 vs 테스트 162~182 를 구별할 수 있나 (LightGBM, Silver 칸 그대로, 범주는 코드)
import lightgbm as lgb
R_unseen_id31 = float(card.set_index("col").loc["id_31", "unseen_test_row_rate"])
X = pd.concat([tr[feat], te[feat]])
for c in cat:
    X[c] = X[c].astype("category")
lab = np.r_[np.zeros(len(tr)), np.ones(len(te))]
rng = np.random.RandomState(0); idx = rng.permutation(len(X)); cut = int(len(X) * .7)
m = lgb.LGBMClassifier(n_estimators=200, learning_rate=.1, num_leaves=63, verbose=-1, n_jobs=-1)
m.fit(X.iloc[idx[:cut]], lab[idx[:cut]])
av = roc_auc_score(lab[idx[cut:]], m.predict_proba(X.iloc[idx[cut:]])[:, 1])
imp = pd.Series(m.booster_.feature_importance("gain"), feat).sort_values(ascending=False)
R["drift"]["adversarial_auc_train_vs_test"] = float(av)
R["drift"]["adversarial_top"] = (imp.head(10) / imp.sum()).round(4).to_dict()
# 시간 칸(D 계열·TransactionDT 유사) 빼고 다시
drop_t = set(imp.head(10).index)
feat2 = [c for c in feat if c not in drop_t]
m2 = lgb.LGBMClassifier(n_estimators=200, learning_rate=.1, num_leaves=63, verbose=-1, n_jobs=-1)
m2.fit(X.iloc[idx[:cut]][feat2], lab[idx[:cut]])
R["drift"]["adversarial_auc_without_top10"] = float(roc_auc_score(lab[idx[cut:]], m2.predict_proba(X.iloc[idx[cut:]][feat2])[:, 1]))
fig, ax = plt.subplots(1, 2, figsize=(10, 3.4))
t = imp.head(10).iloc[::-1] / imp.sum() * 100
ax[0].barh(t.index, t.values, color=ORANGE); ax[0].set_xlabel("구별 기여 %")
ax[0].set_title(f"학습기간 vs 테스트기간 구별 AUC {av:.3f}")
# 브라우저 버전(id_31) 상위 값의 주별 비중: 새 버전이 나오며 학습 때 값이 사라진다
idw = s[s.id_31.notna()]
topv = idw.id_31.value_counts().head(6).index
share = pd.crosstab(idw.day // 7, idw.id_31.where(idw.id_31.isin(topv), "기타"), normalize="index") * 100
for c in [v for v in topv]:
    ax[1].plot(share.index * 7, share[c], label=c, lw=1.4)
ax[1].axvline(TR[1], color=GRAY, ls="--"); ax[1].axvline(TE[0], color=RED, ls="--")
ax[1].set_xlabel("거래일"); ax[1].set_ylabel("주별 비중 %"); ax[1].legend(frameon=False, fontsize=7)
ax[1].set_title(f"id_31(브라우저 버전): 테스트 행의 {R_unseen_id31:.0%}가 학습에 없던 값")
fig.tight_layout(); fig.savefig(OUT / "dp07_drift.png"); plt.close(fig)
print("drift done", round(time.time() - t0), flush=True)

# ---------------- 7. identity 결합 · 상호작용 ----------------
hi = s.groupby("has_identity").isFraud.agg(["mean", "size"])
R["identity"] = {"rate": float(s.has_identity.mean()), "fraud_with": float(hi.loc[1, "mean"]), "fraud_without": float(hi.loc[0, "mean"]),
                 "n_with": int(hi.loc[1, "size"])}
pc = s.pivot_table(index="ProductCD", columns="has_identity", values="isFraud", aggfunc="mean") * 100
pn = s.pivot_table(index="ProductCD", columns="has_identity", values="isFraud", aggfunc="size")
R["interaction"] = {"productcd_x_identity_fraud_pct": pc.round(2).fillna(-1).to_dict(), "counts": pn.fillna(0).astype(int).to_dict()}
fig, ax = plt.subplots(1, 2, figsize=(10, 3.4))
ax[0].bar(["신원 정보 없음", "신원 정보 있음"], [hi.loc[0, "mean"] * 100, hi.loc[1, "mean"] * 100], color=[GRAY, RED])
for i, (r, n) in enumerate(zip(hi["mean"], hi["size"])):
    ax[0].text(i, r * 100, f"{r:.2%}\n{n:,}건", ha="center", va="bottom", fontsize=9)
ax[0].set_ylabel("사기율 %"); ax[0].set_title(f"신원 테이블은 거래의 {R['identity']['rate']:.1%}에만 붙는다")
ax[0].set_ylim(0, hi["mean"].max() * 130)
x = np.arange(len(pc)); w = .38
ax[1].bar(x - w / 2, pc[0].fillna(0), w, color=GRAY, label="신원 없음")
ax[1].bar(x + w / 2, pc[1].fillna(0), w, color=RED, label="신원 있음")
for i, v in enumerate(pc[1]):
    if pd.isna(v):
        ax[1].text(i + w / 2, .3, "거래\n없음", ha="center", fontsize=7, color=GRAY)
ax[1].set_xticks(x, pc.index); ax[1].set_xlabel("ProductCD"); ax[1].set_ylabel("사기율 %"); ax[1].legend(frameon=False)
ax[1].set_title("상품 종류마다 '신원 유무' 효과가 다르다 (상호작용)")
fig.tight_layout(); fig.savefig(OUT / "dp08_identity.png"); plt.close(fig)

# ---------------- 0. 칸 그룹별 형식·결측 ----------------
import re
GROUPS = [("TransactionAmt", r"TransactionAmt$"), ("ProductCD", r"ProductCD$"), ("card1~6", r"card\d$"), ("addr1~2", r"addr\d$"),
          ("dist1~2", r"dist\d$"), ("P·R_emaildomain", r"[PR]_emaildomain$"), ("C1~14", r"C\d+$"), ("D1~15", r"D\d+$"),
          ("M1~9", r"M\d$"), ("V1~339", r"V\d+$"), ("id_01~38", r"id_\d+$"), ("DeviceType·Info", r"Device(Type|Info)$")]
rows = []
for g, pat in GROUPS:
    cs = [c for c in feat if re.match(pat, c)]
    if not cs:
        continue
    mr = s[cs].isna().mean()
    allmiss = s[cs].isna().all(axis=1)
    kinds = {"수치": sum(pd.api.types.is_numeric_dtype(s[c]) for c in cs)}
    kinds["문자"] = len(cs) - kinds["수치"]
    rows.append({"group": g, "n_cols": len(cs), "numeric": kinds["수치"], "text": kinds["문자"],
                 "miss_mean": float(mr.mean()), "miss_min": float(mr.min()), "miss_max": float(mr.max()),
                 "rows_all_missing": float(allmiss.mean()),
                 "fraud_if_all_missing": float(y[allmiss].mean()) if allmiss.any() else None,
                 "fraud_if_any_present": float(y[~allmiss].mean()) if (~allmiss).any() else None,
                 "n_unique_max": int(s[cs].nunique().max())})
gt = pd.DataFrame(rows)
R["groups"] = gt.round(4).to_dict("records")
fig, ax = plt.subplots(figsize=(10, 3.6))
yy = np.arange(len(gt))[::-1]
ax.barh(yy, gt.miss_mean * 100, color=BLUE, label="칸 평균 결측률")
ax.scatter(gt.miss_max * 100, yy, color=RED, zorder=3, s=14, label="그룹 내 최대")
for i, r_ in zip(yy, gt.itertuples()):
    ax.text(102, i, f"{r_.n_cols}칸", va="center", fontsize=8, color=GRAY)
ax.set_yticks(yy, gt.group); ax.set_xlim(0, 110); ax.set_xlabel("결측률 %"); ax.legend(frameon=False, fontsize=8, loc="upper center")
ax.set_title("칸 그룹별 결측률 (Silver 422칸)")
fig.tight_layout(); fig.savefig(OUT / "dp00_groups.png"); plt.close(fig)

R["elapsed_sec"] = round(time.time() - t0)
json.dump(R, open(OUT / "profile.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
print("done", R["elapsed_sec"], flush=True)
