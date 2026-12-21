"""점수 구간을 바꿔도 서버 판정과 같은 구간이 나오는지 확인. 초기값(51/71/81) 결과는 그대로여야 한다."""
from decimal import Decimal
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ml"))

from training.evaluate import approve_checks, policy_metrics, policy_points, score_band  # noqa: E402


def bands(signal, auth, block):
    return {"normal": 0.0, "risk_signal": signal / 100, "step_up_auth": auth / 100, "block": block / 100}


def test_every_cutoff_matches_server_comparison():
    scores = np.array([v / 1000 for v in range(1001)])
    for cutoff in range(1, 99):
        found = score_band(scores, bands(cutoff, cutoff + 1, cutoff + 2)) != "normal"
        expected = [Decimal(str(s)) >= Decimal(cutoff) / 100 for s in scores]
        assert found.tolist() == expected, cutoff


def test_initial_policy_boundaries():
    assert score_band([0.5099, 0.51, 0.7099, 0.71, 0.8099, 0.81]).tolist() == [
        "normal", "risk_signal", "risk_signal", "step_up_auth", "step_up_auth", "block"]
    assert policy_points() == {"normal": 0, "risk_signal": 51, "step_up_auth": 71, "block": 81}


@pytest.mark.parametrize("cutoffs", [(71, 71, 81), (51, 81, 71), (0, 71, 81), (51, 71, 101), (51, 70.5, 81)])
def test_invalid_policy_is_rejected(cutoffs):
    with pytest.raises(ValueError):
        policy_points(bands(*cutoffs))


def test_changed_policy_is_recorded_and_named():
    y, p = [0, 1, 0, 1], [0.10, 0.66, 0.70, 0.90]
    with pytest.raises(ValueError, match="policy_version"):
        policy_metrics(y, p, bands(51, 66, 81))
    result = policy_metrics(y, p, bands(51, 66, 81), "v2-51-66-81")
    assert result["policy_version"] == "v2-51-66-81"
    assert result["policy_points"]["step_up_auth"] == 66
    assert result["at_step_up"]["recall"] == 1.0
    names = [row["name"] for row in approve_checks(result, result)]
    assert "66점+ Recall 유지" in names and "81점+ Recall 유지" in names


def test_result_saved_before_policy_points_keeps_initial_names():
    old = policy_metrics([0, 1], [0.1, 0.9])
    del old["policy_points"]
    assert [row["name"] for row in approve_checks(old, old)][1:3] == ["81점+ Recall 유지", "71점+ Recall 유지"]
