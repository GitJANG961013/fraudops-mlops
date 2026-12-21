"""평가·재학습 기준. 01(최초 학습)과 03(재학습)이 같은 함수를 쓴다.

- pick_threshold / metrics : 후보 모델끼리 같은 Recall 에서 비교할 때 사용
- policy_metrics           : 서버 점수 정책(51/71/81) 그대로 운영 성능을 잴 때 사용
- should_retrain / approve : 03 재학습 실행 조건·승인 기준 (approve 는 policy_metrics 기준)
- select_candidate         : 03 여러 후보(LightGBM·XGBoost) 중 적용 검토 대상 선택
"""
import numpy as np
from sklearn.metrics import (average_precision_score, f1_score, precision_recall_curve,
                             precision_score, recall_score, roc_auc_score)

from config import (APPROVE_MAX_BLOCK_RATE_CHANGE, CANDIDATE_MODELS, APPROVE_MAX_PRECISION_DROP, APPROVE_MAX_RECALL_DROP,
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


def policy_points(bands: dict | None = None) -> dict:
    """구간 이름별 시작 점수(0~100 정수). bands 를 안 주면 config 의 초기값(51/71/81)을 쓴다."""
    bands = POLICY_BANDS if bands is None else bands
    if list(bands) != list(POLICY_BANDS):
        raise ValueError(f"구간은 {list(POLICY_BANDS)} 순서로 모두 있어야 함: {list(bands)}")
    points = {n: round(v * 100) for n, v in bands.items()}
    if any(abs(v * 100 - points[n]) > 1e-6 for n, v in bands.items()):
        raise ValueError(f"구간 시작 점수는 1점 단위여야 함: {bands}")
    edges = list(points.values())
    if edges[0] != 0 or edges[-1] > 100 or any(a >= b for a, b in zip(edges, edges[1:])):
        raise ValueError(f"구간 시작 점수는 0에서 시작해 100 이하로 커져야 함: {points}")
    return points


def score_band(p, bands: dict | None = None) -> np.ndarray:
    """서버와 같은 방식으로 구간 이름을 붙인다 (원점수 >= 시작 점수 / 100).

    점수에 100 을 곱해 비교하면 0.55 * 100 = 55.00000000000001 이라 55점대가 아래 구간으로 밀린다.
    """
    points = policy_points(bands)
    edges = [v / 100 for v in points.values()]
    idx = np.searchsorted(edges, np.asarray(p, dtype=float), side="right") - 1
    return np.array(list(points), dtype=object)[np.clip(idx, 0, len(edges) - 1)]


def policy_metrics(y, p, bands: dict | None = None, policy_version: str | None = None) -> dict:
    """서버 정책 구간 기준 운영 성능. 초기값과 다른 구간을 쓰면 policy_version 도 함께 준다.

    at_block       : 즉시 차단 시작 점수(초기값 81) 이상을 사기 판정으로 봤을 때
    at_step_up     : 추가 인증 시작 점수(초기값 71) 이상을 사기 판정으로 봤을 때
    policy_points  : 이 결과를 잴 때 쓴 구간별 시작 점수
    bands          : 구간별 거래 비중·구간 내 사기율·전체 사기 중 그 구간 몫
    """
    y = np.asarray(y).astype(int)
    points = policy_points(bands)
    if policy_version is None:
        if points != policy_points():
            raise ValueError("초기값과 다른 구간에는 policy_version 이 필요함")
        policy_version = POLICY_VERSION
    band = score_band(p, bands)
    names = list(points)

    def at(min_band):
        hit = np.isin(band, names[names.index(min_band):])
        tp = int((hit & (y == 1)).sum())
        return {"rate": float(hit.mean()), "precision": tp / max(int(hit.sum()), 1), "recall": tp / max(int(y.sum()), 1)}

    by_band = {}
    for n in names:
        m = band == n
        by_band[n] = {"n": int(m.sum()), "share": float(m.mean()),
                      "fraud_rate": float(y[m].mean()) if m.any() else 0.0,
                      "fraud_captured": float(y[m].sum() / max(y.sum(), 1))}
    return {"policy_version": policy_version, "policy_points": points, "pr_auc": float(average_precision_score(y, p)),
            "at_block": at("block"), "at_step_up": at("step_up_auth"), "bands": by_band}


def should_retrain(n_new_confirmed: int, n_new_fraud: int) -> bool:
    """03 재학습 실행 조건: pending 은 세지 않는다 (확정 라벨만)."""
    return n_new_confirmed >= RETRAIN_MIN_NEW_LABELS and n_new_fraud >= RETRAIN_MIN_NEW_FRAUD


def approve_checks(candidate: dict, champion: dict) -> list[dict]:
    """approve() 의 조건별 결과. 화면·기록용 구조: [{"name", "actual", "passed"}, ...]"""
    gain = candidate["pr_auc"] - champion["pr_auc"]
    cb, hb = candidate["at_block"], champion["at_block"]
    cs, hs = candidate["at_step_up"], champion["at_step_up"]
    points = candidate.get("policy_points") or policy_points()  # 예전 결과에는 없음 → 초기값
    auth, block = points["step_up_auth"], points["block"]
    rate_change = abs(cb["rate"] - hb["rate"]) / max(hb["rate"], 1e-9)
    rows = [
        (f"PR-AUC +{APPROVE_MIN_PR_AUC_GAIN} 이상", f"{gain:+.4f}", gain >= APPROVE_MIN_PR_AUC_GAIN),
        (f"{block}점+ Recall 유지", f"{cb['recall'] - hb['recall']:+.4f}", cb["recall"] >= hb["recall"] - APPROVE_MAX_RECALL_DROP),
        (f"{auth}점+ Recall 유지", f"{cs['recall'] - hs['recall']:+.4f}", cs["recall"] >= hs["recall"] - APPROVE_MAX_RECALL_DROP),
        (f"{block}점+ Precision 하락 <= {APPROVE_MAX_PRECISION_DROP}", f"{hb['precision'] - cb['precision']:+.4f}",
         hb["precision"] - cb["precision"] <= APPROVE_MAX_PRECISION_DROP),
        (f"{block}점+ 비율 변화 <= {APPROVE_MAX_BLOCK_RATE_CHANGE:.0%}", f"{rate_change:.1%}", rate_change <= APPROVE_MAX_BLOCK_RATE_CHANGE),
    ]
    return [{"name": n, "actual": a, "passed": bool(ok)} for n, a, ok in rows]


def approve(candidate: dict, champion: dict) -> tuple[bool, str]:
    """03 승인 기준. 같은 고정 평가 거래에서 policy_metrics() 로 잰 dict 두 개를 받는다."""
    checks = approve_checks(candidate, champion)
    return (all(c["passed"] for c in checks),
            " / ".join(f"{'OK' if c['passed'] else 'NG'} {c['name']} (실제 {c['actual']})" for c in checks))


def select_candidate(candidates: dict, champion: dict) -> dict:
    """여러 후보 중 운영 적용 검토 대상을 고른다 (2026-12-15 진행안 ②-3~6).

    candidates: {후보 이름: {"selection_ap": 선택 구간 AP, "policy": 평가 거래 policy_metrics()}}
    champion  : 같은 평가 거래에서 잰 운영 모델 policy_metrics()
    순서: 선택 구간 AP 내림차순(같으면 CANDIDATE_MODELS 순) → 후보별 approve() → 통과한 첫 후보.
    통과 후보가 없으면 decision="keep_champion".
    """
    if not candidates:
        raise ValueError("후보가 없음")
    order = {k: i for i, k in enumerate(CANDIDATE_MODELS)}
    for name, c in candidates.items():
        ap = c.get("selection_ap")
        if ap is None or not np.isfinite(ap):
            raise ValueError(f"{name}: selection_ap 없음 또는 NaN")
    ranking = sorted(candidates, key=lambda k: (-candidates[k]["selection_ap"], order.get(k, len(order)), k))
    results, selected = {}, None
    for rank, name in enumerate(ranking, 1):
        ok, reason = approve(candidates[name]["policy"], champion)
        results[name] = {"rank": rank, "selection_ap": float(candidates[name]["selection_ap"]),
                         "pr_auc": float(candidates[name]["policy"]["pr_auc"]),
                         "approved": ok, "reason": reason,
                         "checks": approve_checks(candidates[name]["policy"], champion)}
        if ok and selected is None:
            selected = name
    if selected is None:
        summary = "모든 후보가 승인 기준 미달 → 운영 모델 유지"
    elif selected == ranking[0]:
        summary = f"선택 구간 AP 1위 {selected} 승인 통과 → 적용 검토 대상"
    else:
        summary = f"1위 {ranking[0]} 미달, 다음 순위 {selected} 승인 통과 → 적용 검토 대상"
    return {"decision": "propose" if selected else "keep_champion", "selected": selected,
            "ranking": ranking, "candidates": results, "summary": summary,
            "champion_pr_auc": float(champion["pr_auc"]),
            "policy_version": champion.get("policy_version", POLICY_VERSION)}
