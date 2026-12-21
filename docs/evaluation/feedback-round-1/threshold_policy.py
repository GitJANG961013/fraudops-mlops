"""이미 정한 51·71·81점 정책을 인접 임계값과 비교해 점검한다. 기준을 새로 찾는 코드가 아니다. (v1, 검증 102~130일 / 평가 162~182일).

사용: python threshold_policy.py --bundle fraudops-model-v1.zip --silver ml/data/silver/train.parquet [--scores 저장할.parquet]
  --scores 파일이 이미 있으면 채점을 건너뛴다. 새로 학습하지 않으며, 결과는 이 폴더의 CSV 와 PNG 로 저장한다.
"""
import argparse
import hashlib
import json
import pickle
import sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "ml"))
V1_SHA256 = "1c5ed802184d573ff8860a1bb5396199f0b58b382dc0818b2d78228161f7b9d7"
PERIODS = {"검증 102~130일": (102, 130), "평가 162~182일": (162, 182)}
BLOCK_FEE, AUTH_FEE, AUTH_PREVENT = 50.0, 1.0, 0.80   # 관리자 화면(ModelErrors.tsx)의 기본 가정값


def score(bundle, silver):
    from skops import io
    from serving.predictor import FraudPredictor
    if hashlib.sha256(bundle.read_bytes()).hexdigest() != V1_SHA256:
        raise ValueError("인계받은 v1 묶음과 다른 파일")
    with ZipFile(bundle) as z:
        payload = z.read(next(n for n in z.namelist() if n.endswith("/model.skops")))
        types = io.get_untrusted_types(data=payload)
        if not set(types) <= {"collections.OrderedDict", "lightgbm.basic.Booster", "lightgbm.sklearn.LGBMClassifier"}:
            raise ValueError(f"예상하지 못한 형식: {types}")
        model = io.loads(payload, trusted=types)
        root = "artifacts/models/1/"
        builder = pickle.loads(z.read(root + "feature_builder.pkl"))
        schema, meta, samples = (json.loads(z.read(root + n)) for n in ("input_schema.json", "meta.json", "samples.json"))
    model.set_params(n_jobs=4)
    print("self_check", FraudPredictor(model, builder, schema, meta, samples).self_check())
    s = pd.read_parquet(silver)
    s = s[s.day.between(102, 130) | s.day.between(162, 182)]
    p = np.concatenate([model.predict_proba(builder.transform(s.iloc[i:i + 20000]))[:, 1] for i in range(0, len(s), 20000)])
    return pd.DataFrame({"TransactionID": s.TransactionID.values, "day": s.day.values,
                         "amount": s.TransactionAmt.values.astype(float), "fraud": s.isFraud.values == 1, "p": p})


def policy(q, auth, block, fee=BLOCK_FEE, auth_fee=AUTH_FEE, prevent=AUTH_PREVENT):
    """auth 점 미만 통과 / auth~block 추가 인증 / block 점 이상 차단. 점수는 서버처럼 내림한다."""
    x, f = np.floor(q.p * 100), q.fraud
    low, mid, high = x < auth, (x >= auth) & (x < block), x >= block
    missed, leaked = q.amount[f & low].sum(), q.amount[f & mid].sum() * (1 - prevent)
    return {"추가 인증 기준": auth, "차단 기준": block, "미탐 사기": int((f & low).sum()), "미탐 금액": missed,
            "정상 차단": int((~f & high).sum()), "사기 차단": int((f & high).sum()),
            "추가 인증": int(mid.sum()), "인증 중 정상": int((~f & mid).sum()),
            "차단 정밀도": (f & high).sum() / max(high.sum(), 1),
            "예시 비용": missed + leaked + (~f & high).sum() * fee + mid.sum() * auth_fee}


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--bundle", type=Path); a.add_argument("--silver", type=Path); a.add_argument("--scores", type=Path)
    a = a.parse_args()
    if a.scores and a.scores.exists():
        data = pd.read_parquet(a.scores)
    else:
        data = score(a.bundle, a.silver)
        if a.scores:
            data.to_parquet(a.scores, index=False)
    parts = {n: data[data.day.between(*d)] for n, d in PERIODS.items()}
    c = policy(parts["평가 162~182일"], 71, 81)
    if (c["미탐 사기"], c["정상 차단"], c["추가 인증"]) != (1334, 170, 147):
        raise ValueError(f"기존 v1 결과와 다름: {c}")

    rows, bands = [], []
    for name, q in parts.items():
        x = np.floor(q.p * 100); days = q.day.nunique()
        for t in (61, 66, 71, 76, 81):
            rows.append({"구간": name, "바꾼 기준": "추가 인증", **policy(q, t, 81)})
        for t in (71, 76, 81, 86, 91):
            rows.append({"구간": name, "바꾼 기준": "차단", **policy(q, 71, t)})
        for t in (41, 46, 51, 56, 61):
            m = (x >= t) & (x < 71)
            bands.append({"구간": name, "종류": "위험 신호", "시작": t, "끝": 71, "거래": int(m.sum()), "하루 평균": m.sum() / days,
                          "사기": int(q.fraud[m].sum()), "사기 비율": q.fraud[m].mean(), "사기 금액": q.amount[m & q.fraud].sum()})
        for lo, hi in [(0, 41)] + [(t, t + 5) for t in range(41, 96, 5)] + [(96, 101)]:
            m = (x >= lo) & (x < hi)
            bands.append({"구간": name, "종류": "점수대", "시작": lo, "끝": hi, "거래": int(m.sum()), "하루 평균": m.sum() / days,
                          "사기": int(q.fraud[m].sum()), "사기 비율": q.fraud[m].mean(), "사기 금액": q.amount[m & q.fraud].sum()})
    pd.DataFrame(rows).to_csv(HERE / "threshold-policy-thresholds.csv", index=False, encoding="utf-8-sig", float_format="%.4f")
    pd.DataFrame(bands).to_csv(HERE / "threshold-policy-bands.csv", index=False, encoding="utf-8-sig", float_format="%.4f")

    sens = []
    for name, q in parts.items():
        for af in (1, 5, 10, 20, 30, 35, 40, 50, 75, 100):
            grid = [policy(q, t, 81, auth_fee=af) for t in range(1, 82, 5)]
            b = min(grid, key=lambda r: r["예시 비용"])
            sens.append({"구간": name, "가정": "인증 1건 비용", "단가": af, "최저 비용 기준": b["추가 인증 기준"],
                         "최저 비용": b["예시 비용"], "현재 정책 비용": policy(q, 71, 81, auth_fee=af)["예시 비용"]})
        for fee in (10, 20, 50, 70, 100, 200):
            grid = [policy(q, 71, t, fee=fee) for t in range(71, 97, 5)]
            b = min(grid, key=lambda r: r["예시 비용"])
            sens.append({"구간": name, "가정": "정상 차단 1건 비용", "단가": fee, "최저 비용 기준": b["차단 기준"],
                         "최저 비용": b["예시 비용"], "현재 정책 비용": policy(q, 71, 81, fee=fee)["예시 비용"]})
    pd.DataFrame(sens).to_csv(HERE / "threshold-policy-sensitivity.csv", index=False, encoding="utf-8-sig", float_format="%.2f")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    fonts = {f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams["font.family"] = next((f for f in ("Malgun Gothic", "NanumGothic", "Noto Sans CJK KR") if f in fonts), "DejaVu Sans")
    b = pd.DataFrame(bands); b = b[(b.종류 == "점수대") & (b.시작 >= 41)]
    fig, ax = plt.subplots(figsize=(10, 4.8))
    for (name, color, dx) in (("검증 102~130일", "#4F46E5", -1.05), ("평가 162~182일", "#F59E0B", 1.05)):
        g = b[b.구간 == name]; pos = g.시작 + 2.5 + dx
        ax.bar(pos, g["사기 비율"] * 100, width=2, color=color, label=name)
        for px, v in zip(pos, g["사기 비율"] * 100):
            ax.text(px, v + 1, f"{v:.0f}", ha="center", fontsize=8)
    for t, label in ((51, "51 위험 신호"), (71, "71 추가 인증"), (81, "81 차단")):
        ax.axvline(t, color="#111827", lw=1.2); ax.text(t + .3, 103, label, fontsize=10, fontweight="bold")
    ax.set_ylim(0, 110); ax.set_xticks(list(range(41, 102, 5))); ax.set_xlabel("위험 점수 (5점 단위)"); ax.set_ylabel("그 점수대의 사기 비율 (%)")
    ax.set_title("점수가 높을수록 실제 사기 비율도 높은가 (v1, 점검용)", loc="left", fontweight="bold"); ax.legend(loc="upper left", bbox_to_anchor=(0, .92), frameon=False)
    for s in ("top", "right"): ax.spines[s].set_visible(False)
    fig.tight_layout(); fig.savefig(HERE / "threshold-policy-bands.png", dpi=150)
    print(pd.DataFrame(rows).round(4).to_string()); print(pd.DataFrame(sens).round(0).to_string())


if __name__ == "__main__":
    main()
