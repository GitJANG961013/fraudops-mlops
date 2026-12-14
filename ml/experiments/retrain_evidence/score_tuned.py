"""튜닝된 LightGBM(시드 42) 테스트 점수 저장 → 대표 오류 사례용."""
import json, sys
from pathlib import Path
import pandas as pd
REPO = Path(sys.argv[1]); RAW = Path(sys.argv[2]); OUT = Path(sys.argv[3])
sys.path.insert(0, str(REPO / "ml"))
from preprocessing.silver import build
from preprocessing.features import FeatureBuilder
import lightgbm as lgb
R = json.load(open(OUT / "results.json")); p = R["results"]["lightgbm_tuned"][0]["params"]
s = build(pd.read_csv(RAW / "train_transaction.csv.gz", low_memory=False), pd.read_csv(RAW / "train_identity.csv", low_memory=False))
tr, te = s[s.day.between(1, 145)], s[s.day.between(162, 182)]
fb = FeatureBuilder().fit(tr); y = tr.isFraud.values.astype(int); pw = float((y == 0).sum() / (y == 1).sum())
m = lgb.LGBMClassifier(n_estimators=800, learning_rate=0.05, subsample=0.8, subsample_freq=1, scale_pos_weight=pw, n_jobs=-1, verbose=-1, max_depth=-1, random_state=42, **p).fit(fb.transform(tr), y)
S = pd.read_parquet(OUT / "test_scores.parquet"); assert (S.TransactionID.values == te.TransactionID.values).all()
S["lightgbm_tuned_s42"] = m.predict_proba(fb.transform(te))[:, 1]
cols = ["TransactionID", "day", "TransactionAmt", "ProductCD", "card4", "card6", "P_emaildomain", "has_identity", "DeviceType"]
S = S.merge(te[cols], on="TransactionID"); S.to_parquet(OUT / "test_scores.parquet", index=False); print("ok", round(S.lightgbm_tuned_s42.mean(), 4))
