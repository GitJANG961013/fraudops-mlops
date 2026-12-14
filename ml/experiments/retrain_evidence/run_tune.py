"""XGBoost·LightGBM 동일 예산 튜닝. 선택 = 146~161일 AP(시드 42). 테스트 162~182일은 최종 설정만 시드 3개로 채점."""
import json, sys, time, itertools
from pathlib import Path
import numpy as np, pandas as pd
REPO = Path(sys.argv[1]); RAW = Path(sys.argv[2]); OUT = Path(sys.argv[3])
sys.path.insert(0, str(REPO / "ml"))
from preprocessing.silver import build
from preprocessing.features import FeatureBuilder
from training.evaluate import policy_metrics, approve
from sklearn.metrics import average_precision_score, roc_auc_score
import xgboost as xgb, lightgbm as lgb
R = json.load(open(OUT / "results.json"))
s = build(pd.read_csv(RAW / "train_transaction.csv.gz", low_memory=False), pd.read_csv(RAW / "train_identity.csv", low_memory=False))
tr, es, te = s[s.day.between(1, 145)], s[s.day.between(146, 161)], s[s.day.between(162, 182)]
fb = FeatureBuilder().fit(tr)
Xtr, Xes, Xte = fb.transform(tr), fb.transform(es), fb.transform(te)
ytr, yes, yte = tr.isFraud.values.astype(int), es.isFraud.values.astype(int), te.isFraud.values.astype(int); amt = te.TransactionAmt.values
pw = float((ytr == 0).sum() / (ytr == 1).sum())
XB = dict(n_estimators=800, learning_rate=0.05, subsample=0.8, tree_method="hist", scale_pos_weight=pw, n_jobs=-1)
LB = dict(n_estimators=800, learning_rate=0.05, subsample=0.8, subsample_freq=1, scale_pos_weight=pw, n_jobs=-1, verbose=-1, max_depth=-1)
grids = {
 "xgboost": [dict(max_depth=d, min_child_weight=m, colsample_bytree=c) for d, m, c in [(6,1,0.5),(8,1,0.5),(10,1,0.5),(12,1,0.5),(8,10,0.5),(12,10,0.5),(8,1,0.8),(12,1,0.3)]],
 "lightgbm": [dict(num_leaves=n, min_child_samples=m, colsample_bytree=c) for n, m, c in [(31,50,0.5),(63,50,0.5),(127,50,0.5),(255,50,0.5),(127,200,0.5),(255,200,0.5),(127,50,0.8),(255,50,0.3)]],
}
def make(kind, p, seed):
    return xgb.XGBClassifier(random_state=seed, **XB, **p) if kind == "xgboost" else lgb.LGBMClassifier(random_state=seed, **LB, **p)
tune = {}
for kind, grid in grids.items():
    tune[kind] = []
    for p in grid:
        t1 = time.time(); m = make(kind, p, 42).fit(Xtr, ytr)
        ap = float(average_precision_score(yes, m.predict_proba(Xes)[:, 1]))
        tune[kind].append({"params": p, "es_ap": ap, "sec": round(time.time() - t1)}); print(kind, p, round(ap, 4), flush=True)
final = {}
for kind in grids:
    best = max(tune[kind], key=lambda r: r["es_ap"])["params"]; runs = []
    for seed in [42, 11, 101]:
        p = make(kind, best, seed).fit(Xtr, ytr).predict_proba(Xte)[:, 1]; pts = np.floor(p * 100)
        bands = {k: {"normal": int((mk & (yte == 0)).sum()), "fraud": int((mk & (yte == 1)).sum()), "fraud_amt": float(amt[mk & (yte == 1)].sum())}
                 for k, mk in [("below71", pts < 71), ("pass71_81", (pts >= 71) & (pts < 81)), ("block81", pts >= 81)]}
        pm = policy_metrics(yte, p); ok, why = approve(pm, R["results"]["v1"]["policy"])
        runs.append({"model": f"{kind}_tuned_s{seed}", "seed": seed, "params": best, "ap": float(average_precision_score(yte, p)),
                     "roc_auc": float(roc_auc_score(yte, p)), "policy": pm, "bands": bands, "approve": ok, "approve_reason": why})
        print(kind, "tuned", seed, round(runs[-1]["ap"], 4), ok, flush=True)
    R["results"][f"{kind}_tuned"] = runs
R["tuning"] = {"selection": "146~161일 AP, 시드 42, 후보 8개씩 동일 예산", "fixed": {"n_estimators": 800, "learning_rate": 0.05, "subsample": 0.8}, "grid": tune}
json.dump(R, open(OUT / "results.json", "w"), ensure_ascii=False, indent=1, default=float)
