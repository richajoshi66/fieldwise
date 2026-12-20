"""Turn independent signals about a field into a probability that it is right.

The model's own opinion of its answer is not one of the signals. The signals
are things the code can check:

    present          a value was extracted (rather than "not printed")
    agrees           a second, sampled reading by the model gave the same value
    grounded         the value appears in independent OCR of the page
    validator        a check involving the field passed or failed
    page_readable    independent OCR found at least one amount on the page

A logistic regression maps them to a probability. It may also carry one offset
per field (``field:total_price``), because fields differ in how often they go
wrong. A field the model has no offset for gets none, which is the pooled
estimate. The model is fitted offline on a held-out split (``evals/calibrate.py``),
stored as a small versioned JSON file, and applied here with plain arithmetic, so
serving it needs no ML library.
"""

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from importlib import resources
from typing import Any

from fieldwise.pipeline.validators.arithmetic import FieldSignal

SIGNALS: tuple[str, ...] = (
    "present",
    "agrees",
    "present_and_grounded",
    "validator_pass",
    "validator_fail",
    "absent_on_unreadable_page",
)
FIELD_PREFIX = "field:"


@dataclass(frozen=True)
class FieldEvidence:
    field: str
    present: bool
    agrees: bool
    grounded: bool
    validator: FieldSignal
    page_readable: bool = True


def feature_values(evidence: FieldEvidence) -> dict[str, float]:
    """Every feature this evidence switches on, by name. A model uses those it has weights for."""
    values = {
        "present": evidence.present,
        "agrees": evidence.agrees,
        "present_and_grounded": evidence.present and evidence.grounded,
        "validator_pass": evidence.validator == "pass",
        "validator_fail": evidence.validator == "fail",
        "absent_on_unreadable_page": not evidence.present and not evidence.page_readable,
        f"{FIELD_PREFIX}{evidence.field}": True,
    }
    return {name: float(value) for name, value in values.items()}


def is_feature(name: str) -> bool:
    return name in SIGNALS or (name.startswith(FIELD_PREFIX) and len(name) > len(FIELD_PREFIX))


@dataclass(frozen=True)
class ConfidenceModel:
    version: str
    intercept: float
    weights: Mapping[str, float] = dataclass_field(hash=False)
    trained_on: str

    def __post_init__(self) -> None:
        unknown = [name for name in self.weights if not is_feature(name)]
        if unknown:
            raise ValueError(f"unknown confidence features: {', '.join(unknown)}")

    @property
    def per_field(self) -> bool:
        return any(name.startswith(FIELD_PREFIX) for name in self.weights)

    def probability(self, evidence: FieldEvidence) -> float:
        values = feature_values(evidence)
        z = self.intercept + sum(w * values.get(name, 0.0) for name, w in self.weights.items())
        return 1.0 / (1.0 + math.exp(-z))

    def to_json(self) -> str:
        record = {
            "version": self.version,
            "trained_on": self.trained_on,
            "intercept": self.intercept,
            "weights": dict(self.weights),
        }
        return json.dumps(record, indent=2) + "\n"

    @classmethod
    def from_json(cls, text: str) -> "ConfidenceModel":
        data: dict[str, Any] = json.loads(text)
        return cls(
            version=str(data["version"]),
            intercept=float(data["intercept"]),
            weights={str(name): float(w) for name, w in data["weights"].items()},
            trained_on=str(data["trained_on"]),
        )


def load_confidence_model(version: str) -> ConfidenceModel:
    text = (
        resources.files("fieldwise.pipeline")
        .joinpath("calibration", f"{version}.json")
        .read_text(encoding="utf-8")
    )
    return ConfidenceModel.from_json(text)
