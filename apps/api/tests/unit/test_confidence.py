import json
import math

import pytest

from fieldwise.pipeline.confidence import (
    ConfidenceModel,
    FieldEvidence,
    feature_values,
    load_confidence_model,
)

STRONG = FieldEvidence("total_price", present=True, agrees=True, grounded=True, validator="pass")
WEAK = FieldEvidence("total_price", present=True, agrees=False, grounded=False, validator="fail")
SIGNAL_WEIGHTS = {
    "present": 0.5,
    "agrees": 1.0,
    "present_and_grounded": 0.5,
    "validator_pass": 2.0,
    "validator_fail": -3.0,
    "absent_on_unreadable_page": -1.0,
}


def test_grounding_counts_only_for_an_extracted_value() -> None:
    absent = FieldEvidence("tax_price", present=False, agrees=True, grounded=True, validator="none")

    assert feature_values(absent)["present_and_grounded"] == 0.0
    assert feature_values(STRONG)["present_and_grounded"] == 1.0
    assert feature_values(WEAK)["validator_fail"] == 1.0
    assert feature_values(absent)["field:tax_price"] == 1.0


def test_an_unreadable_page_counts_only_against_an_empty_field() -> None:
    absent = FieldEvidence("tax_price", False, True, False, "none", page_readable=False)
    present = FieldEvidence("tax_price", True, True, False, "none", page_readable=False)

    assert feature_values(absent)["absent_on_unreadable_page"] == 1.0
    assert feature_values(present)["absent_on_unreadable_page"] == 0.0


def test_probability_is_the_logistic_of_the_weighted_signals() -> None:
    model = ConfidenceModel("v", intercept=-1.0, weights=SIGNAL_WEIGHTS, trained_on="t")

    assert model.probability(STRONG) == pytest.approx(1 / (1 + math.exp(-3.0)))
    assert model.probability(WEAK) < 0.05
    assert not model.per_field


def test_a_per_field_offset_applies_only_to_its_field() -> None:
    model = ConfidenceModel("v", 0.0, {**SIGNAL_WEIGHTS, "field:tax_price": -2.0}, "t")
    other = FieldEvidence("cash_price", True, True, True, "pass")
    tax = FieldEvidence("tax_price", True, True, True, "pass")

    assert model.per_field
    assert model.probability(tax) < model.probability(other)
    assert model.probability(other) == pytest.approx(1 / (1 + math.exp(-4.0)))


def test_the_model_round_trips_through_json() -> None:
    model = ConfidenceModel("v1", 0.25, {**SIGNAL_WEIGHTS, "field:x": 0.5}, "cord:validation")

    assert ConfidenceModel.from_json(model.to_json()) == model


def test_a_model_with_unknown_features_is_refused() -> None:
    data = json.loads(ConfidenceModel("v", 0.0, SIGNAL_WEIGHTS, "t").to_json())
    data["weights"]["ocr_mood"] = 1.0

    with pytest.raises(ValueError, match="unknown confidence features: ocr_mood"):
        ConfidenceModel.from_json(json.dumps(data))
    with pytest.raises(ValueError, match="field:"):
        ConfidenceModel("v", 0.0, {"field:": 1.0}, "t")


@pytest.mark.parametrize("version", ["receipt_v1-cord", "receipt_v1-cord-mild"])
def test_the_shipped_receipt_models_rank_strong_evidence_higher(version: str) -> None:
    model = load_confidence_model(version)

    assert model.probability(STRONG) > model.probability(WEAK)
