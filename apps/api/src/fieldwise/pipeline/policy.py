"""Turn an accuracy target into a confidence threshold, and say what it did on test.

Each confidence model ships with its operating curve
(``calibration/<version>.curve.json``, written by ``evals/calibrate.py``):

    validation   risk-coverage of the model on the split it was fitted on. The
                 threshold for a target is chosen here, as in the evaluation.
    test         risk-coverage on held-out data: what that threshold actually
                 achieved. Shown to whoever sets the target, so the promise and
                 the measurement are side by side.
"""

import json
from dataclasses import dataclass
from importlib import resources
from typing import Any


@dataclass(frozen=True)
class CurvePoint:
    threshold: float
    coverage: float
    accuracy: float


@dataclass(frozen=True)
class OperatingCurve:
    version: str
    validation: tuple[CurvePoint, ...]
    test: tuple[CurvePoint, ...]

    @classmethod
    def from_json(cls, text: str) -> "OperatingCurve":
        data: dict[str, Any] = json.loads(text)

        def points(rows: list[dict[str, float]]) -> tuple[CurvePoint, ...]:
            return tuple(
                CurvePoint(float(r["threshold"]), float(r["coverage"]), 1 - float(r["risk"]))
                for r in rows
            )

        return cls(str(data["version"]), points(data["validation"]), points(data["test"]))

    def threshold_for(self, target: float) -> float | None:
        """The lowest threshold whose accepted validation fields reach ``target``, or ``None``."""
        reached = [p.threshold for p in self.validation if p.accuracy >= target]
        return min(reached) if reached else None

    @staticmethod
    def _at(points: tuple[CurvePoint, ...], threshold: float) -> CurvePoint:
        """The curve point a threshold lands on: the last group it still accepts."""
        accepted = [p for p in points if p.threshold >= threshold]
        if not accepted:
            return CurvePoint(threshold, 0.0, 1.0)
        return min(accepted, key=lambda p: p.threshold)

    def on_validation(self, threshold: float) -> CurvePoint:
        return self._at(self.validation, threshold)

    def on_test(self, threshold: float) -> CurvePoint:
        return self._at(self.test, threshold)


def load_operating_curve(version: str) -> OperatingCurve:
    text = (
        resources.files("fieldwise.pipeline")
        .joinpath("calibration", f"{version}.curve.json")
        .read_text(encoding="utf-8")
    )
    return OperatingCurve.from_json(text)
