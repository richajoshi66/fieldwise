import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from evals.metrics import (
    CurvePoint,
    aurc,
    brier_score,
    expected_calibration_error,
    log_loss,
    risk_coverage,
    threshold_for_accuracy,
    wilson_interval,
)


def test_risk_coverage_accepts_tied_confidences_together() -> None:
    curve = risk_coverage([0.9, 0.9, 0.5, 0.1], [True, False, True, False])

    assert curve == [
        CurvePoint(0.9, 0.5, 0.5),
        CurvePoint(0.5, 0.75, 1 / 3),
        CurvePoint(0.1, 1.0, 0.5),
    ]


def test_a_perfect_ranking_has_lower_aurc_than_a_reversed_one() -> None:
    correct = [True, True, True, False]

    good = aurc([0.9, 0.8, 0.7, 0.1], correct)
    bad = aurc([0.1, 0.2, 0.3, 0.9], correct)

    assert good == pytest.approx(0.25 * 0.25)
    assert bad > good


def test_calibration_error_is_zero_when_stated_confidence_matches_accuracy() -> None:
    confidence = [0.75] * 4 + [1.0] * 2
    correct = [True, True, True, False, True, True]

    assert expected_calibration_error(confidence, correct) == pytest.approx(0.0)
    assert expected_calibration_error([0.9, 0.9], [False, False]) == pytest.approx(0.9)


def test_brier_score() -> None:
    assert brier_score([1.0, 0.0, 0.5], [True, False, True]) == pytest.approx(0.25 / 3)


def test_threshold_is_the_lowest_that_reaches_the_target() -> None:
    confidence = [0.99, 0.95, 0.9, 0.6, 0.3]
    correct = [True, True, True, False, False]

    assert threshold_for_accuracy(confidence, correct, 0.99) == 0.9
    assert threshold_for_accuracy(confidence, correct, 0.7) == 0.6
    assert threshold_for_accuracy([0.9], [False], 0.5) is None


def test_mismatched_or_empty_inputs_are_rejected() -> None:
    with pytest.raises(ValueError, match="same length"):
        risk_coverage([0.5], [True, False])
    with pytest.raises(ValueError, match="at least one"):
        brier_score([], [])


def test_wilson_interval_stays_inside_zero_and_one_at_the_extremes() -> None:
    assert wilson_interval(0, 0) == (0.0, 1.0)
    low, high = wilson_interval(50, 50)
    assert 0.92 < low < 1.0
    assert high == pytest.approx(1.0)


@given(st.lists(st.tuples(st.floats(0, 1), st.booleans()), min_size=1, max_size=50))
def test_the_curve_ends_at_full_coverage_with_the_overall_error_rate(
    pairs: list[tuple[float, bool]],
) -> None:
    confidence = [c for c, _ in pairs]
    correct = [r for _, r in pairs]

    last = risk_coverage(confidence, correct)[-1]

    assert last.coverage == 1.0
    assert last.risk == pytest.approx(correct.count(False) / len(correct))
    assert 0.0 <= expected_calibration_error(confidence, correct) <= 1.0


def test_log_loss_punishes_confident_mistakes_and_clips_certainty() -> None:
    assert log_loss([0.9, 0.9], [True, False]) > log_loss([0.9, 0.1], [True, False])
    assert log_loss([1.0], [False]) == pytest.approx(-math.log(1e-6))
