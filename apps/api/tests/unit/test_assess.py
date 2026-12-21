"""Assessing extracted fields: evidence from the second reading, the page and the checks."""

from fieldwise.pipeline.assess import RECEIPT_KINDS, assess_receipt
from fieldwise.pipeline.confidence import load_confidence_model
from fieldwise.pipeline.page import Box, OcrLine
from fieldwise.pipeline.receipt import AMOUNT_FIELDS, ReceiptExtraction

EMPTY = dict.fromkeys(AMOUNT_FIELDS)


def _receipt(**amounts: str) -> ReceiptExtraction:
    return ReceiptExtraction.model_validate({"items": [], **EMPTY, **amounts})


LINES = [
    OcrLine("SUBTOTAL 50.000", 0.99, Box(0.1, 0.5, 0.9, 0.55)),
    OcrLine("TOTAL 55.000", 0.97, Box(0.1, 0.6, 0.9, 0.65)),
]


def test_every_receipt_field_is_assessed_in_order() -> None:
    assessment = assess_receipt(_receipt(), _receipt(), LINES)
    assert [f.name for f in assessment.fields] == list(RECEIPT_KINDS)


def test_evidence_records_agreement_grounding_and_readability() -> None:
    answer = _receipt(subtotal_price="50.000", total_price="55.000", tax_price="5.000")
    second = _receipt(subtotal_price="50.000", total_price="56.000", tax_price="5.000")
    fields = {f.name: f for f in assess_receipt(answer, second, LINES).fields}

    total = fields["total_price"]
    assert (total.evidence.present, total.evidence.agrees, total.evidence.grounded) == (
        True,
        False,
        True,
    )
    assert total.grounding is not None
    assert total.grounding.box == Box(0.1, 0.6, 0.9, 0.65)

    tax = fields["tax_price"]
    assert (tax.evidence.agrees, tax.evidence.grounded, tax.grounding) == (True, False, None)

    cash = fields["cash_price"]
    assert (cash.evidence.present, cash.evidence.agrees) == (False, True)
    assert all(f.evidence.page_readable for f in fields.values())


def test_a_page_without_amounts_is_marked_unreadable() -> None:
    blank = [OcrLine("THANK YOU", 0.9, Box(0, 0, 1, 0.1))]
    assessment = assess_receipt(_receipt(), _receipt(), blank)
    assert not any(f.evidence.page_readable for f in assessment.fields)


def test_confidences_are_probabilities_for_every_field() -> None:
    answer = _receipt(subtotal_price="50.000", total_price="55.000", tax_price="5.000")
    second = _receipt(subtotal_price="50.000", total_price="55.000", tax_price="6.000")
    assessment = assess_receipt(answer, second, LINES)
    confidences = assessment.confidences(load_confidence_model("receipt_v1-cord-mild"))
    assert set(confidences) == set(RECEIPT_KINDS)
    assert all(0 < c < 1 for c in confidences.values())
    # Found on the page and read the same twice beats neither.
    assert confidences["total_price"] > confidences["tax_price"]
