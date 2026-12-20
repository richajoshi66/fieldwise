import json
import math

import pytest

from fieldwise.pipeline.confidence import (
    FEATURES,
    ConfidenceModel,
    FieldEvidence,
    feature_vector,
    load_confidence_model,
)

STRONG = FieldEvidence(present=True, agrees=True, grounded=True, validator="pass")
WEAK = FieldEvidence(present=True, agrees=False, grounded=False, validator="fail")


def test_grounding_counts_only_for_an_extracted_value() -> None:
    absent = FieldEvidence(present=False, agrees=True, grounded=True, validator="none")

    assert feature_vector(absent) == (0.0, 1.0, 0.0, 0.0, 0.0)
    assert feature_vector(STRONG) == (1.0, 1.0, 1.0, 1.0, 0.0)
    assert feature_vector(WEAK) == (1.0, 0.0, 0.0, 0.0, 1.0)


def test_probability_is_the_logistic_of_the_weighted_signals() -> None:
    model = ConfidenceModel("v", intercept=-1.0, weights=(0.5, 1.0, 0.5, 2.0, -3.0), trained_on="t")

    assert model.probability(STRONG) == pytest.approx(1 / (1 + math.exp(-3.0)))
    assert model.probability(WEAK) < 0.05


def test_the_model_round_trips_through_json() -> None:
    model = ConfidenceModel("v1", 0.25, (1.0, 2.0, 3.0, 4.0, 5.0), "cord:validation")

    assert ConfidenceModel.from_json(model.to_json()) == model


def test_a_model_for_other_features_is_refused() -> None:
    data = json.loads(ConfidenceModel("v", 0.0, (0.0,) * len(FEATURES), "t").to_json())
    data["features"] = ["present", "agrees"]

    with pytest.raises(ValueError, match="different features"):
        ConfidenceModel.from_json(json.dumps(data))
    with pytest.raises(ValueError, match="expected 5 weights"):
        ConfidenceModel("v", 0.0, (1.0,), "t")


def test_the_shipped_receipt_model_loads_and_ranks_strong_evidence_higher() -> None:
    model = load_confidence_model("receipt_v1-cord")

    assert model.probability(STRONG) > model.probability(WEAK)
