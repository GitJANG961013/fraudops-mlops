"""XGBoost 추가 실험: run_exp.py 와 같은 분할·전처리·평가. 결과를 results.json 에 'xgboost' 로 추가."""
import json, sys, time
from pathlib import Path
import numpy as np, pandas as pd
REPO = Path(sys.argv[1]); RAW = Path(sys.argv[2]); OUT = Path(sys.argv[3])
sys.path.insert(0, str(REPO / "ml"))
from preprocessing.silver import build
from preprocessing.features import FeatureBuilder
from training.evaluate import policy_metrics, approve
from sklearn.metrics import average_precision_score, roc_auc_score
import xgboost as xgb
R = json.load(open(OUT / "results.json"))
s = build(pd.read_csv(RAW / "train_transaction.csv.gz", low_memory=False), pd.read_csv(RAW / "train_identity.csv", low_memory=False))
tr, es, te = s[s.day.between(1, 145)], s[s.day.between(146, 161)], s[s.day.between(162, 182)]
fb = FeatureBuilder().fit(tr)
Xtr, Xes, Xte = fb.transform(tr), fb.transform(es), fb.transform(te)
ytr, yes, yte = tr.isFraud.values.astype(int), es.isFraud.values.astype(int), te.isFraud.values.astype(int); amt = te.TransactionAmt.values
pw = float((ytr == 0).sum() / (ytr == 1).sum())
params = dict(n_estimators=800, learning_rate=0.05, max_depth=8, subsample=0.8, colsample_bytree=0.5, min_child_weight=1,
              tree_method="hist", scale_pos_weight=pw, n_jobs=-1, eval_metric="aucpr")
runs = []; S = pd.read_parquet(OUT / "test_scores.parquet")
assert (S.TransactionID.values == te.TransactionID.values).all()
for seed in [42, 11, 101]:
    t1 = time.time(); m = xgb.XGBClassifier(random_state=seed, **params).fit(Xtr, ytr)
    p = m.predict_proba(Xte)[:, 1]; pts = np.floor(p * 100)
    bands = {k: {"normal": int((mk & (yte == 0)).sum()), "fraud": int((mk & (yte == 1)).sum()), "fraud_amt": float(amt[mk & (yte == 1)].sum())}
             for k, mk in [("below71", pts < 71), ("pass71_81", (pts >= 71) & (pts < 81)), ("block81", pts >= 81)]}
    pm = policy_metrics(yte, p); ok, why = approve(pm, R["results"]["v1"]["policy"])
    r = {"model": f"xgboost_s{seed}", "seed": seed, "ap": float(average_precision_score(yte, p)), "roc_auc": float(roc_auc_score(yte, p)),
         "policy": pm, "bands": bands, "fit_seconds": round(time.time() - t1, 1), "es_ap": float(average_precision_score(yes, m.predict_proba(Xes)[:, 1])),
         "approve": ok, "approve_reason": why}
    print(r["model"], round(r["ap"], 4), bands, ok, flush=True); runs.append(r); S[f"xgboost_s{seed}"] = p
R["results"]["xgboost"] = runs; R["xgboost_params"] = {k: v for k, v in params.items() if k != "n_jobs"}
json.dump(R, open(OUT / "results.json", "w"), ensure_ascii=False, indent=1, default=float); S.to_parquet(OUT / "test_scores.parquet", index=False)
