"""데이터 특성 → 모델 적합성 확인 실험. 특성 하나씩 '처리를 바꾸거나 없앴을 때' AP 가 어떻게 변하는지 본다.

구간: 학습 1~145일 / 테스트 162~182일 (재학습 근거 실험과 동일). 시드 42 한 번.
LightGBM 은 v1 설정(트리 800, 잎 127)을 기준으로 한 가지씩만 바꾼다.
선형·신경망은 학습 시간 때문에 학습 구간에서 층화 표본 200,000건만 쓰고, 같은 표본으로 LightGBM 기준선도 다시 잰다.
사용: python ablation.py <repo> <raw 폴더> <profile.json 폴더>
"""
import json, sys, time
from pathlib import Path
import numpy as np, pandas as pd
import lightgbm as lgb
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler, QuantileTransformer, OneHotEncoder, KBinsDiscretizer
from sklearn.model_selection import train_test_split

REPO, RAW, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, str(REPO / "ml"))
from preprocessing.silver import build
from preprocessing.features import FeatureBuilder

t0 = time.time()
rd = lambda n: pd.read_csv(RAW / n if (RAW / n).exists() else RAW / (n + ".gz"), low_memory=False)
s = build(rd("train_transaction.csv"), rd("train_identity.csv"))
TR, TE = (1, 145), (162, 182)
tr, te = s[s.day.between(*TR)], s[s.day.between(*TE)]
fb = FeatureBuilder().fit(tr)
Xtr, Xte = fb.transform(tr).astype("float32"), fb.transform(te).astype("float32")
ytr, yte = tr.isFraud.values.astype(int), te.isFraud.values.astype(int)
pw = float((ytr == 0).sum() / ytr.sum())
P = dict(n_estimators=800, learning_rate=0.05, num_leaves=127, subsample=0.8, subsample_freq=1, colsample_bytree=0.5,
         min_child_samples=50, scale_pos_weight=pw, n_jobs=-1, verbose=-1, random_state=42)
prof = json.load(open(OUT / "profile.json", encoding="utf-8"))
res = {"setup": {"train_days": TR, "test_days": TE, "n_train": len(ytr), "n_test": len(yte), "n_features": Xtr.shape[1],
                 "test_fraud": int(yte.sum()), "seed": 42}}
# 이어서 실행: 이미 끝난 항목은 건너뛴다
_prev = OUT / "ablation.json"
if _prev.exists():
    _b = _prev.read_bytes()
    try:
        _old = json.loads(_b.decode("utf-8"))
    except UnicodeDecodeError:
        _old = json.loads(_b.decode("cp949"))
    res.update({k: v for k, v in _old.items() if k not in ("setup", "elapsed_sec")})
print("ready", Xtr.shape, round(time.time() - t0), flush=True)


def rec(key, desc, p, t1, **kw):
    res[key] = {"desc": desc, "ap": float(average_precision_score(yte, p)), "roc_auc": float(roc_auc_score(yte, p)),
                "block81_share": float((p >= .81).mean()), "fit_sec": round(time.time() - t1), **kw}
    print(key, round(res[key]["ap"], 4), res[key]["fit_sec"], flush=True)
    json.dump(res, open(OUT / "ablation.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def lgbm(key, desc, X1, X2, y1=ytr, **over):
    if key in res:
        return
    t1 = time.time(); m = lgb.LGBMClassifier(**{**P, **over}).fit(X1, y1); rec(key, desc, m.predict_proba(X2)[:, 1], t1)


# --- LightGBM: 특성 처리 하나씩 바꾸기 (전체 학습 구간) ---
lgbm("lgbm_base", "LightGBM v1 설정, 결측 그대로(NaN)", Xtr, Xte)
med = Xtr.median()
lgbm("lgbm_median", "결측을 학습 중앙값으로 채움 (비었다는 정보 지움)", Xtr.fillna(med), Xte.fillna(med))
lgbm("lgbm_no_weight", "불균형 가중치(scale_pos_weight) 끔", Xtr, Xte, scale_pos_weight=1.0)
keepV = set(prof["redundancy"]["keep_list"])
cols_dedup = [c for c in Xtr.columns if not (c.startswith("V") and c[1:].isdigit()) or c in keepV]
lgbm("lgbm_dedupV", f"V 칸 |r|>0.9 묶음당 1칸만 ({len(cols_dedup)}피처)", Xtr[cols_dedup], Xte[cols_dedup])
cols_noagg = [c for c in Xtr.columns if not (c.startswith("uid_") or c.endswith("_freq") or c == "amt_to_uid_mean")]
lgbm("lgbm_no_highcard_agg", f"고카디널리티 보조 피처(빈도·고객 집계) 제거 ({len(cols_noagg)}피처)", Xtr[cols_noagg], Xte[cols_noagg])

# --- 무작위 분할 vs 시간 분할 ---
if "lgbm_random_split" not in res:
    allX = fb.transform(s[s.day.between(1, 182)]).astype("float32"); ally = s.isFraud.values.astype(int)
    a1, a2, b1, b2 = train_test_split(allX, ally, test_size=.2, random_state=42, stratify=ally)
    t1 = time.time(); m = lgb.LGBMClassifier(**P).fit(a1, b1)
    rec("lgbm_random_split", "무작위 80/20 분할 (미래 거래가 학습에 섞임, 같은 FeatureBuilder)", np.zeros(len(yte)) , t1)
    res["lgbm_random_split"]["ap"] = float(average_precision_score(b2, m.predict_proba(a2)[:, 1]))
    res["lgbm_random_split"]["roc_auc"] = None; res["lgbm_random_split"]["block81_share"] = None
    res["lgbm_random_split"]["note"] = "AP 는 무작위 20% 보류분 기준. FeatureBuilder 는 1~145일 fit 그대로 사용"
    print("random split AP", res["lgbm_random_split"]["ap"], flush=True)
    del allX, a1, a2

# --- 표본 200,000건: 선형·신경망 vs 같은 표본 LightGBM ---
idx, _ = train_test_split(np.arange(len(ytr)), train_size=200_000, random_state=42, stratify=ytr)
Xs, ys = Xtr.iloc[idx], ytr[idx]
lgbm("lgbm_200k", "LightGBM v1 설정, 표본 200k", Xs, Xte, y1=ys, scale_pos_weight=float((ys == 0).sum() / ys.sum()))
meds = Xs.median().fillna(0)
miss_cols = [c for c in Xs.columns if Xs[c].isna().any()]


def dense(X, indicators=False, slog=False):
    Z = X.fillna(meds)
    if slog:
        Z = np.sign(Z) * np.log1p(np.abs(Z))
    if indicators:
        Z = pd.concat([Z, X[miss_cols].isna().astype("float32").add_suffix("_na")], axis=1)
    return Z.values.astype("float64")


def lr(key, desc, A, B, max_iter):
    if key in res:
        return
    t1 = time.time()
    m = LogisticRegression(class_weight="balanced", max_iter=max_iter, random_state=42).fit(A, ys)
    rec(key, desc, m.predict_proba(B)[:, 1], t1, n_iter=int(m.n_iter_[0]), max_iter=max_iter)


sc = StandardScaler().fit(dense(Xs))
lr("lr_mlcamp_300", "LR: 중앙값+표준화, max_iter 300 (기존 설정)", sc.transform(dense(Xs)), sc.transform(dense(Xte)), 300)
lr("lr_converged", "LR: 같은 전처리, max_iter 3000 (수렴 확인)", sc.transform(dense(Xs)), sc.transform(dense(Xte)), 3000)
sc2 = StandardScaler().fit(dense(Xs, True, True))
lr("lr_log_na", "LR: + 부호로그(왜도) + 결측 표시 칸", sc2.transform(dense(Xs, True, True)), sc2.transform(dense(Xte, True, True)), 3000)
# 구간화 원-핫: 각 칸 20분위 + 결측 구간 → 선형 모델도 '구간별 다른 기울기' 를 배울 수 있음
if "lr_binned" not in res:
    kb = KBinsDiscretizer(n_bins=20, encode="ordinal", strategy="quantile", quantile_method="averaged_inverted_cdf", subsample=200_000, random_state=42)
    Fs = Xs.fillna(meds); kb.fit(Fs.values)
    def binned(X):
        o = kb.transform(X.fillna(meds).values)
        o = np.where(X.isna().values, -1, o)
        return o
    oh = OneHotEncoder(handle_unknown="ignore", min_frequency=20, dtype=np.float32).fit(binned(Xs))
    Bs, Bt = oh.transform(binned(Xs)), oh.transform(binned(Xte))
    t1 = time.time()
    m = LogisticRegression(class_weight="balanced", max_iter=1000, C=0.1, solver="lbfgs", random_state=42).fit(Bs, ys)
    rec("lr_binned", f"LR: 20분위 구간화 원-핫 ({Bs.shape[1]:,}칸, 비선형·결측을 구간으로)", m.predict_proba(Bt)[:, 1], t1, n_iter=int(m.n_iter_[0]))

# 신경망 (sklearn MLP, 같은 크기 256-128): 표준화 vs 분위변환+결측표시
def mlp(key, desc, A, B):
    if key in res:
        return
    t1 = time.time()
    m = MLPClassifier(hidden_layer_sizes=(256, 128), alpha=1e-4, batch_size=2048, learning_rate_init=1e-3, max_iter=30,
                      early_stopping=True, validation_fraction=.1, n_iter_no_change=5, random_state=42).fit(A, ys)
    rec(key, desc, m.predict_proba(B)[:, 1], t1, epochs=int(m.n_iter_))
sc3 = StandardScaler().fit(dense(Xs))
mlp("mlp_standard", "MLP: 중앙값+표준화 (기존 PyTorch MLP 와 같은 방식)", np.clip(sc3.transform(dense(Xs)), -5, 5), np.clip(sc3.transform(dense(Xte)), -5, 5))
qt = QuantileTransformer(output_distribution="normal", n_quantiles=200, subsample=200_000, random_state=42).fit(dense(Xs, True))
mlp("mlp_quantile_na", "MLP: 분위 정규변환(왜도·스케일) + 결측 표시 칸", qt.transform(dense(Xs, True)), qt.transform(dense(Xte, True)))

res["elapsed_sec"] = round(time.time() - t0)
json.dump(res, open(OUT / "ablation.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("done", res["elapsed_sec"], flush=True)
