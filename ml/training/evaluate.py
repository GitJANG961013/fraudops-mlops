"""평가·임계값·재학습 승인 기준. 01(최초 학습)과 03(재학습)이 같은 함수를 쓴다."""
import numpy as np
from sklearn.metrics import (average_precision_score, f1_score, precision_recall_curve,
                             precision_score, recall_score, roc_auc_score)

from config import (APPROVE_MAX_PRECISION_DROP, APPROVE_MIN_PR_AUC_GAIN, APPROVE_MIN_RECALL,
                     MIN_RECALL, RETRAIN_MIN_NEW_FRAUD, RETRAIN_MIN_NEW_LABELS)


def pick_threshold(y, p, min_recall: float = MIN_RECALL) -> float:
    """Recall >= min_recall 을 지키는 임계값 중 Precision 이 가장 높은 값."""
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


def should_retrain(n_new_confirmed: int, n_new_fraud: int) -> bool:
    """03 재학습 실행 조건: pending 은 세지 않는다 (확정 라벨만)."""
    return n_new_confirmed >= RETRAIN_MIN_NEW_LABELS and n_new_fraud >= RETRAIN_MIN_NEW_FRAUD


def approve(candidate: dict, champion: dict) -> tuple[bool, str]:
    """03 승인 기준: 같은 고정 검증셋에서 비교한 지표 dict 두 개를 받는다."""
    gain = candidate["pr_auc"] - champion["pr_auc"]
    drop = champion["precision"] - candidate["precision"]
    checks = {
        f"PR-AUC +{APPROVE_MIN_PR_AUC_GAIN} 이상 (실제 {gain:+.4f})": gain >= APPROVE_MIN_PR_AUC_GAIN,
        f"Recall >= {APPROVE_MIN_RECALL} (실제 {candidate['recall']:.3f})": candidate["recall"] >= APPROVE_MIN_RECALL,
        f"Precision 하락 <= {APPROVE_MAX_PRECISION_DROP} (실제 {drop:+.4f})": drop <= APPROVE_MAX_PRECISION_DROP,
    }
    return all(checks.values()), " / ".join(f"{'OK' if v else 'NG'} {k}" for k, v in checks.items())
