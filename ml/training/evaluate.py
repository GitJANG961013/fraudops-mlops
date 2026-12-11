"""평가·재학습 기준. 01(최초 학습)과 03(재학습)이 같은 함수를 쓴다.

- pick_threshold / metrics : 후보 모델끼리 같은 Recall 에서 비교할 때 사용
- policy_metrics           : 서버 점수 정책(51/71/81) 그대로 운영 성능을 잴 때 사용
- should_retrain / approve : 03 재학습 실행 조건·승인 기준 (approve 는 policy_metrics 기준)
"""
import numpy as np
from sklearn.metrics import (average_precision_score, f1_score, precision_recall_curve,
                             precision_score, recall_score, roc_auc_score)

from config import (APPROVE_MAX_BLOCK_RATE_CHANGE, APPROVE_MAX_PRECISION_DROP, APPROVE_MAX_RECALL_DROP,
                     APPROVE_MIN_PR_AUC_GAIN, MIN_RECALL, POLICY_BANDS, POLICY_VERSION,
                     RETRAIN_MIN_NEW_FRAUD, RETRAIN_MIN_NEW_LABELS)


def pick_threshold(y, p, min_recall: float = MIN_RECALL) -> float:
    """Recall >= min_recall 을 지키는 임계값 중 Precision 이 가장 높은 값 (후보 비교용)."""
    prec, rec, thr = precision_recall_curve(y, p)
    ok = rec[:-1] >= min_recall
    if not ok.any():
        return float(thr[0])
    i = np.argmax(np.where(ok, prec[:-1], -1))
    return float(thr[i])


def metrics(y, p, threshold: float) -> dict:
    yhat = (p >= threshold).astype(int)
    return {
        "pr_auc": float(average_precision_score(y, p)),
        "roc_auc": float(roc_auc_score(y, p)),
        "precision": float(precision_score(y, yhat, zero_division=0)),
        "recall": float(recall_score(y, yhat)),
        "f1": float(f1_score(y, yhat)),
        "threshold": float(threshold),
        "flagged_rate": float(yhat.mean()),
    }


def score_band(p) -> np.ndarray:
    """서버와 같은 방식으로 구간 이름을 붙인다 (원점수 x 100 을 내림한 점수로 경계 비교)."""
    pts = np.floor(np.asarray(p, dtype=float) * 100)
    names = list(POLICY_BANDS)
    edges = [POLICY_BANDS[n] * 100 for n in names]
    idx = np.searchsorted(edges, pts, side="right") - 1
    return np.array(names, dtype=object)[np.clip(idx, 0, len(names) - 1)]


def policy_metrics(y, p) -> dict:
    """서버 정책 구간 기준 운영 성능.

    at_block       : 81점 이상(즉시 차단)을 사기 판정으로 봤을 때
    at_step_up     : 71점 이상(추가 인증 + 차단)을 사기 판정으로 봤을 때
    bands          : 구간별 거래 비중·구간 내 사기율·전체 사기 중 그 구간 몫
    """
    y = np.asarray(y).astype(int)
    band = score_band(p)
    names = list(POLICY_BANDS)

    def at(min_band):
        hit = np.isin(band, names[names.index(min_band):])
        tp = int((hit & (y == 1)).sum())
        return {"rate": float(hit.mean()), "precision": tp / max(int(hit.sum()), 1), "recall": tp / max(int(y.sum()), 1)}

    bands = {}
    for n in names:
        m = band == n
        bands[n] = {"n": int(m.sum()), "share": float(m.mean()),
                    "fraud_rate": float(y[m].mean()) if m.any() else 0.0,
                    "fraud_captured": float(y[m].sum() / max(y.sum(), 1))}
    return {"policy_version": POLICY_VERSION, "pr_auc": float(average_precision_score(y, p)),
            "at_block": at("block"), "at_step_up": at("step_up_auth"), "bands": bands}


def should_retrain(n_new_confirmed: int, n_new_fraud: int) -> bool:
    """03 재학습 실행 조건: pending 은 세지 않는다 (확정 라벨만)."""
    return n_new_confirmed >= RETRAIN_MIN_NEW_LABELS and n_new_fraud >= RETRAIN_MIN_NEW_FRAUD


def approve(candidate: dict, champion: dict) -> tuple[bool, str]:
    """03 승인 기준. 같은 고정 valid 에서 policy_metrics() 로 잰 dict 두 개를 받는다."""
    gain = candidate["pr_auc"] - champion["pr_auc"]
    cb, hb = candidate["at_block"], champion["at_block"]
    cs, hs = candidate["at_step_up"], champion["at_step_up"]
    rate_change = abs(cb["rate"] - hb["rate"]) / max(hb["rate"], 1e-9)
    checks = {
        f"PR-AUC +{APPROVE_MIN_PR_AUC_GAIN} 이상 (실제 {gain:+.4f})": gain >= APPROVE_MIN_PR_AUC_GAIN,
        f"81점+ Recall 유지 (실제 {cb['recall'] - hb['recall']:+.4f})": cb["recall"] >= hb["recall"] - APPROVE_MAX_RECALL_DROP,
        f"71점+ Recall 유지 (실제 {cs['recall'] - hs['recall']:+.4f})": cs["recall"] >= hs["recall"] - APPROVE_MAX_RECALL_DROP,
        f"81점+ Precision 하락 <= {APPROVE_MAX_PRECISION_DROP} (실제 {hb['precision'] - cb['precision']:+.4f})":
            hb["precision"] - cb["precision"] <= APPROVE_MAX_PRECISION_DROP,
        f"81점+ 비율 변화 <= {APPROVE_MAX_BLOCK_RATE_CHANGE:.0%} (실제 {rate_change:.1%})": rate_change <= APPROVE_MAX_BLOCK_RATE_CHANGE,
    }
    return all(checks.values()), " / ".join(f"{'OK' if v else 'NG'} {k}" for k, v in checks.items())
