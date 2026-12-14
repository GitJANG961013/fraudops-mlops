import json, sys
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from sklearn.metrics import precision_recall_curve
plt.rcParams["font.family"] = "NanumGothic"; plt.rcParams["axes.unicode_minus"] = False
OUT = sys.argv[1]; R = json.load(open(f"{OUT}/results.json")); S = pd.read_parquet(f"{OUT}/test_scores.parquet"); D = sys.argv[2]
res = R["results"]
LBL = {"v1": "v1 (현재 운영)", "lgbm_retrain": "LightGBM 재학습", "lgbm_recent_weight": "LightGBM+최근가중치", "xgboost": "XGBoost", "lightgbm_tuned": "LightGBM 튜닝", "xgboost_tuned": "XGBoost 튜닝", "mlp_gold": "PyTorch MLP (Gold)",
       "random_forest": "랜덤포레스트 (mlcamp)", "logistic_regression": "로지스틱 회귀 (mlcamp)", "decision_tree": "결정나무 (mlcamp)", "kyungho_cfg3_raw6": "경호 ③ (원천 6피처)"}
COL = {"v1": "#6b7280", "lgbm_retrain": "#1e3a8a", "lgbm_recent_weight": "#3b82f6", "xgboost": "#7c3aed", "lightgbm_tuned": "#0f172a", "xgboost_tuned": "#4c1d95", "mlp_gold": "#d97706", "random_forest": "#059669",
       "logistic_regression": "#10b981", "decision_tree": "#6ee7b7", "kyungho_cfg3_raw6": "#f59e0b"}
def agg(k):
    r = res[k]
    if isinstance(r, list):
        f = lambda g: np.array([g(x) for x in r])
        return r, f
    return [r], (lambda g: np.array([g(r)]))
rows = []
for k in LBL:
    if k not in res: continue
    runs, f = agg(k)
    ap = f(lambda x: x["ap"]); b = lambda key, cls: f(lambda x: x["bands"][key][cls])
    rows.append(dict(key=k, name=LBL[k], n=len(runs), ap=ap.mean(), ap_sd=ap.std(), roc=f(lambda x: x["roc_auc"]).mean(),
        miss=b("below71", "fraud").mean(), miss_amt=b("below71", "fraud_amt").mean(), step=(b("pass71_81", "normal") + b("pass71_81", "fraud")).mean(),
        step_fraud=b("pass71_81", "fraud").mean(), block_fraud=b("block81", "fraud").mean(), block_normal=b("block81", "normal").mean(),
        rec81=f(lambda x: x["policy"]["at_block"]["recall"]).mean(), prec81=f(lambda x: x["policy"]["at_block"]["precision"]).mean(),
        rec71=f(lambda x: x["policy"]["at_step_up"]["recall"]).mean(), rate81=f(lambda x: x["policy"]["at_block"]["rate"]).mean(),
        approve=("-" if k == "v1" else f"{int(sum(x['approve'] for x in runs))}/{len(runs)}"),
        reason=("" if k == "v1" else runs[0]["approve_reason"])))
T = pd.DataFrame(rows); T.to_csv(f"{D}/summary.csv", index=False)
order = T.sort_values("ap")
# 1 AP bar
fig, ax = plt.subplots(figsize=(9, 4.6))
ax.barh(order.name, order.ap, xerr=order.ap_sd, color=[COL[k] for k in order.key], capsize=3)
for i, (v, sd) in enumerate(zip(order.ap, order.ap_sd)): ax.text(v + sd + 0.006, i, f"{v:.3f}", va="center", fontsize=10)
v1 = T[T.key == "v1"].ap.iloc[0]; ax.axvline(v1, ls="--", c="#6b7280", lw=1); ax.text(v1, len(order) - 0.4, " v1 기준선", color="#6b7280", fontsize=9)
ax.set_xlabel("AP (PR-AUC), 테스트 162~182일 · 오차막대 = 시드 3개 표준편차"); ax.set_xlim(0, max(order.ap) * 1.18)
ax.spines[["top", "right"]].set_visible(False); plt.tight_layout(); plt.savefig(f"{D}/ap.png", dpi=170); plt.close()
# 2 policy outcomes grouped
keys = [k for k in ["v1", "lgbm_retrain", "lightgbm_tuned", "xgboost", "xgboost_tuned", "mlp_gold", "random_forest", "kyungho_cfg3_raw6"] if k in set(T.key)]
sub = T.set_index("key").loc[keys]
fig, axs = plt.subplots(1, 3, figsize=(14, 4.4))
for ax, col, title in zip(axs, ["miss", "block_normal", "step"], ["놓친 사기 (71점 미만 사기, 적을수록 좋음)", "막힌 정상 결제 (81점+ 정상, 적을수록 좋음)", "본인 확인 요청 (71~81점 전체)"]):
    ax.bar(range(len(keys)), sub[col], color=[COL[k] for k in keys])
    for i, v in enumerate(sub[col]): ax.text(i, v, f"{v:,.0f}", ha="center", va="bottom", fontsize=9)
    ax.set_xticks(range(len(keys))); SH={"v1":"v1\n(현재)","lgbm_retrain":"LGBM\n재학습","lgbm_recent_weight":"LGBM\n+최근가중치","xgboost":"XGBoost","lightgbm_tuned":"LGBM\n튜닝","xgboost_tuned":"XGBoost\n튜닝","mlp_gold":"MLP\n(Gold)","random_forest":"RF\n(mlcamp)","kyungho_cfg3_raw6":"경호 ③\n(6피처)"}; ax.set_xticklabels([SH[k] for k in keys], fontsize=8.5)
    ax.set_title(title, fontsize=10.5); ax.spines[["top", "right"]].set_visible(False)
plt.tight_layout(); plt.savefig(f"{D}/policy.png", dpi=170); plt.close()
# 3 PR curves (seed 42)
fig, ax = plt.subplots(figsize=(7, 5))
y = S.isFraud.values
for k in keys + ["logistic_regression"]:
    c = k if k in S else f"{k}_s42"
    if c not in S: continue
    p, r, _ = precision_recall_curve(y, S[c]); ax.plot(r, p, label=LBL[k], color=COL[k], lw=2 if k in ("v1", "lightgbm_tuned") else 1.2)
ax.set_xlabel("재현율 (잡은 사기 비율)"); ax.set_ylabel("정밀도 (막은 것 중 진짜 사기 비율)"); ax.legend(fontsize=8); ax.grid(alpha=.3)
ax.set_title("PR 곡선 · 테스트 162~182일 (시드 42)", fontsize=11); plt.tight_layout(); plt.savefig(f"{D}/pr.png", dpi=170); plt.close()
# 4 v1 decay
P = R["v1_by_period"]; names = ["검증 102~130", "sim 131~161", "테스트 162~182"]
fig, ax = plt.subplots(figsize=(7, 3.6))
for key, lab, c in [("pr_auc", "AP", "#1e3a8a"), ("rec81", "81점+ 재현율", "#d97706")]:
    vals = [P[k]["pr_auc"] if key == "pr_auc" else P[k]["at_block"]["recall"] for k in P]
    ax.plot(names, vals, marker="o", label=lab, color=c)
    for i, v in enumerate(vals): ax.text(i, v + 0.012, f"{v:.3f}", ha="center", fontsize=9)
ax.set_ylim(0, 0.8); ax.legend(); ax.grid(alpha=.3); ax.set_title("v1 성능이 시간이 지나며 떨어짐 (재학습 근거)", fontsize=11)
plt.tight_layout(); plt.savefig(f"{D}/decay.png", dpi=170); plt.close()
# 5 split timeline
fig, ax = plt.subplots(figsize=(10, 2.6))
bars = [("v1 학습", 1, 101, "#9ca3af", 3), ("v1 검증", 102, 130, "#d1d5db", 3), ("후보 학습", 1, 145, "#3b82f6", 2), ("임계값·참고", 146, 161, "#93c5fd", 2), ("공통 테스트", 162, 182, "#dc2626", 1)]
for lab, a, b, c, row in bars:
    ax.barh(row, b - a + 1, left=a, color=c, edgecolor="white"); ax.text((a + b) / 2, row, f"{lab}\n{a}~{b}일", ha="center", va="center", fontsize=8.5, color="black" if c != "#dc2626" else "white")
ax.set_yticks([3, 2, 1]); ax.set_yticklabels(["v1 (12-11)", "재학습 후보", "비교 테스트"]); ax.set_xlim(0, 184); ax.set_xlabel("거래일 (TransactionDT // 86400)")
ax.spines[["top", "right"]].set_visible(False); plt.tight_layout(); plt.savefig(f"{D}/split.png", dpi=170); plt.close()
print(T.round(4).to_string())

G = R["tuning"]["grid"]
fig, axs = plt.subplots(1, 2, figsize=(11, 3.6), sharey=True)
for ax, kind, lab, c in [(axs[0], "lightgbm", "LightGBM", "#1e3a8a"), (axs[1], "xgboost", "XGBoost", "#7c3aed")]:
    rows = G[kind]; names = []
    for r in rows:
        p = r["params"]
        names.append(f"잎{p['num_leaves']}·min{p['min_child_samples']}·열{p['colsample_bytree']}" if kind == "lightgbm" else f"깊이{p['max_depth']}·min{p['min_child_weight']}·열{p['colsample_bytree']}")
    v = [r["es_ap"] for r in rows]; b = int(np.argmax(v))
    ax.bar(range(len(v)), v, color=[c if i == b else "#cbd5e1" for i in range(len(v))])
    for i, x in enumerate(v): ax.text(i, x + 0.003, f"{x:.3f}", ha="center", fontsize=7.5)
    ax.set_xticks(range(len(v))); ax.set_xticklabels(names, rotation=40, ha="right", fontsize=7.5); ax.set_ylim(0.55, 0.71)
    ax.set_title(f"{lab} 후보 8개 · 선택구간(146~161일) AP", fontsize=10); ax.spines[["top", "right"]].set_visible(False)
plt.tight_layout(); plt.savefig(f"{D}/tuning.png", dpi=170); plt.close()
