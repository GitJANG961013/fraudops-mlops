"""재학습 운영 후보(LightGBM·XGBoost) 생성. airflow 재학습이 import 해서 쓴다.

    from training.candidates import make_candidate
    model = make_candidate("xgboost", pos_weight=neg / pos)   # sklearn 형식: fit / predict_proba

설정값은 config.CANDIDATE_PARAMS 한 곳에서 관리한다. 학습은 반드시 DataFrame(X, 열 이름 = fb.feature_names)으로
해야 모델에 피처 이름·순서가 남는다 (백엔드가 feature_name_ / feature_names_in_ 으로 대조).
"""
from config import CANDIDATE_MODELS, CANDIDATE_PARAMS, SEED


def make_candidate(kind: str, pos_weight: float, seed: int = SEED):
    if kind not in CANDIDATE_MODELS:
        raise ValueError(f"운영 후보가 아님: {kind} (가능: {CANDIDATE_MODELS})")
    if not pos_weight > 0:
        raise ValueError(f"pos_weight 는 양수여야 함: {pos_weight}")
    params = {**CANDIDATE_PARAMS[kind], "scale_pos_weight": float(pos_weight), "random_state": seed}
    if kind == "lightgbm":
        from lightgbm import LGBMClassifier
        return LGBMClassifier(**params)
    from xgboost import XGBClassifier
    return XGBClassifier(**params)
