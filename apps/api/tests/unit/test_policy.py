"""Turning an accuracy target into a threshold, on a small hand-made curve."""

import json

import pytest

from fieldwise.pipeline.policy import CurvePoint, OperatingCurve, load_operating_curve

# Higher thresholds accept fewer fields, more of them right.
CURVE = OperatingCurve.from_json(
    json.dumps(
        {
            "version": "toy",
            "validation": [
                {"threshold": 0.2, "coverage": 1.0, "risk": 0.10},
                {"threshold": 0.6, "coverage": 0.8, "risk": 0.04},
                {"threshold": 0.9, "coverage": 0.5, "risk": 0.01},
            ],
            "test": [
                {"threshold": 0.2, "coverage": 1.0, "risk": 0.12},
                {"threshold": 0.6, "coverage": 0.7, "risk": 0.05},
                {"threshold": 0.9, "coverage": 0.4, "risk": 0.02},
            ],
        }
    )
)


@pytest.mark.parametrize(
    ("target", "threshold"), [(0.9, 0.2), (0.95, 0.6), (0.96, 0.6), (0.99, 0.9), (0.995, None)]
)
def test_the_threshold_is_the_lowest_that_reaches_the_target_on_validation(
    target: float, threshold: float | None
) -> None:
    assert CURVE.threshold_for(target) == threshold


def test_a_threshold_lands_on_the_last_group_it_still_accepts() -> None:
    assert CURVE.on_test(0.6) == CurvePoint(0.6, 0.7, 0.95)
    assert CURVE.on_test(0.5) == CurvePoint(0.6, 0.7, 0.95)
    assert CURVE.on_validation(0.1).coverage == 1.0


def test_a_threshold_above_every_point_accepts_nothing() -> None:
    assert CURVE.on_test(0.95) == CurvePoint(0.95, 0.0, 1.0)


def test_the_shipped_curve_reaches_the_default_target() -> None:
    curve = load_operating_curve("receipt_v1-cord-mild")
    threshold = curve.threshold_for(0.98)
    assert threshold is not None
    assert curve.on_validation(threshold).accuracy >= 0.98
    # Accepting more never makes the accepted set more accurate on validation here.
    coverages = [p.coverage for p in sorted(curve.validation, key=lambda p: p.threshold)]
    assert coverages == sorted(coverages, reverse=True)
