"""Turn independent signals about a field into a probability that it is right.

The model's own opinion of its answer is not one of the signals. The signals
are things the code can check:

    present     a value was extracted (rather than "not printed")
    agrees      a second, sampled reading by the model gave the same value
    grounded    the value appears in independent OCR of the page
    validator   an arithmetic check involving the field passed or failed

A logistic regression maps them to a probability. It is fitted offline on a
held-out split (``evals/calibrate.py``), stored as a small versioned JSON file,
and applied here with plain arithmetic, so serving it needs no ML library.
"""

import json
import math
from dataclasses import dataclass
from importlib import resources
from typing import Any

from fieldwise.pipeline.validators.arithmetic import FieldSignal

FEATURES: tuple[str, ...] = (
    "present",
    "agrees",
    "present_and_grounded",
    "validator_pass",
    "validator_fail",
)


@dataclass(frozen=True)
class FieldEvidence:
    present: bool
    agrees: bool
    grounded: bool
    validator: FieldSignal


def feature_vector(evidence: FieldEvidence) -> tuple[float, ...]:
    values = {
        "present": evidence.present,
        "agrees": evidence.agrees,
        "present_and_grounded": evidence.present and evidence.grounded,
        "validator_pass": evidence.validator == "pass",
        "validator_fail": evidence.validator == "fail",
    }
    return tuple(float(values[name]) for name in FEATURES)


@dataclass(frozen=True)
class ConfidenceModel:
    version: str
    intercept: float
    weights: tuple[float, ...]
    trained_on: str

    def __post_init__(self) -> None:
        if len(self.weights) != len(FEATURES):
            raise ValueError(f"expected {len(FEATURES)} weights, got {len(self.weights)}")

    def probability(self, evidence: FieldEvidence) -> float:
        z = self.intercept + sum(
            w * x for w, x in zip(self.weights, feature_vector(evidence), strict=True)
        )
        return 1.0 / (1.0 + math.exp(-z))

    def to_json(self) -> str:
        return (
            json.dumps(
                {
                    "version": self.version,
                    "trained_on": self.trained_on,
                    "features": list(FEATURES),
                    "intercept": self.intercept,
                    "weights": dict(zip(FEATURES, self.weights, strict=True)),
                },
                indent=2,
            )
            + "\n"
        )

    @classmethod
    def from_json(cls, text: str) -> "ConfidenceModel":
        data: dict[str, Any] = json.loads(text)
        if list(data["features"]) != list(FEATURES):
            raise ValueError("confidence model was trained on different features")
        return cls(
            version=str(data["version"]),
            intercept=float(data["intercept"]),
            weights=tuple(float(data["weights"][name]) for name in FEATURES),
            trained_on=str(data["trained_on"]),
        )


def load_confidence_model(version: str) -> ConfidenceModel:
    text = (
        resources.files("fieldwise.pipeline")
        .joinpath("calibration", f"{version}.json")
        .read_text(encoding="utf-8")
    )
    return ConfidenceModel.from_json(text)
