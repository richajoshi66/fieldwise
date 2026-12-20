"""Metrics for confidence scores: is a stated 0.9 really right nine times in ten,
and how much can be accepted automatically at a given accuracy?

Pure functions over parallel sequences: ``confidence[i]`` is the stated
probability that field ``i`` is right, ``correct[i]`` whether it was.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class CurvePoint:
    threshold: float
    coverage: float  # share of fields accepted automatically
    risk: float  # error rate among the accepted fields


def _check(confidence: Sequence[float], correct: Sequence[bool]) -> None:
    if len(confidence) != len(correct):
        raise ValueError("confidence and correct must be the same length")
    if not confidence:
        raise ValueError("need at least one field")


def risk_coverage(confidence: Sequence[float], correct: Sequence[bool]) -> list[CurvePoint]:
    """One point per distinct threshold, from most to least confident.

    Fields with equal confidence are accepted or refused together, because no
    threshold can separate them.
    """
    _check(confidence, correct)
    order = sorted(range(len(confidence)), key=lambda i: -confidence[i])
    points: list[CurvePoint] = []
    errors = 0
    for position, index in enumerate(order):
        accepted = position + 1
        errors += not correct[index]
        is_last = position == len(order) - 1
        if is_last or confidence[order[position + 1]] != confidence[index]:
            points.append(CurvePoint(confidence[index], accepted / len(order), errors / accepted))
    return points


def aurc(confidence: Sequence[float], correct: Sequence[bool]) -> float:
    """Area under the risk-coverage curve (lower is better), as a step function."""
    area = previous = 0.0
    for point in risk_coverage(confidence, correct):
        area += point.risk * (point.coverage - previous)
        previous = point.coverage
    return area


def expected_calibration_error(
    confidence: Sequence[float], correct: Sequence[bool], bins: int = 10
) -> float:
    """Weighted mean gap between stated confidence and observed accuracy, in equal-width bins."""
    _check(confidence, correct)
    total = 0.0
    for b in range(bins):
        low, high = b / bins, (b + 1) / bins
        members = [
            i for i, c in enumerate(confidence) if low <= c < high or (b == bins - 1 and c == 1.0)
        ]
        if members:
            mean_conf = sum(confidence[i] for i in members) / len(members)
            accuracy = sum(correct[i] for i in members) / len(members)
            total += len(members) / len(confidence) * abs(mean_conf - accuracy)
    return total


def brier_score(confidence: Sequence[float], correct: Sequence[bool]) -> float:
    _check(confidence, correct)
    return sum((c - float(r)) ** 2 for c, r in zip(confidence, correct, strict=True)) / len(
        confidence
    )


def log_loss(confidence: Sequence[float], correct: Sequence[bool], eps: float = 1e-6) -> float:
    """Mean negative log-likelihood of the outcomes; punishes confident mistakes hardest."""
    _check(confidence, correct)
    total = 0.0
    for c, right in zip(confidence, correct, strict=True):
        p = min(1 - eps, max(eps, c if right else 1 - c))
        total -= math.log(p)
    return total / len(confidence)


def threshold_for_accuracy(
    confidence: Sequence[float], correct: Sequence[bool], target: float
) -> float | None:
    """The lowest threshold whose accepted fields reach ``target`` accuracy.

    Chosen on development data and then applied, unchanged, to the test split.
    ``None`` if even the most confident group misses the target.
    """
    best = None
    for point in risk_coverage(confidence, correct):
        if 1 - point.risk >= target:
            best = point.threshold
    return best


def wilson_interval(successes: int, trials: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion; sound at small counts and near 0 or 1."""
    if trials == 0:
        return (0.0, 1.0)
    p = successes / trials
    denominator = 1 + z * z / trials
    centre = (p + z * z / (2 * trials)) / denominator
    spread = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / denominator
    return (max(0.0, centre - spread), min(1.0, centre + spread))
