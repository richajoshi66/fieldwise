"""Assess every field of an extracted document: its evidence, where it is on the page,
and, given a confidence model, how likely it is to be right.

This is the step between extraction and review. The evaluations
(``evals/calibrate.py``) and the service use the same functions, so the
numbers published for the confidence model are the numbers the product computes.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from fieldwise.pipeline.confidence import ConfidenceModel, FieldEvidence
from fieldwise.pipeline.freight import (
    FREIGHT_FIELDS,
    FieldKind,
    FreightInvoiceExtraction,
    normalize_field,
)
from fieldwise.pipeline.ground import Grounding, ground_value, page_has_amounts
from fieldwise.pipeline.page import OcrLine
from fieldwise.pipeline.receipt import AMOUNT_FIELDS, ReceiptExtraction
from fieldwise.pipeline.validators.arithmetic import Check, field_signals, receipt_checks
from fieldwise.pipeline.validators.freight import invoice_checks

RECEIPT_KINDS: Mapping[str, FieldKind] = dict.fromkeys(AMOUNT_FIELDS, "amount")


@dataclass(frozen=True)
class FieldAssessment:
    name: str
    kind: str
    value: str | None
    evidence: FieldEvidence
    grounding: Grounding | None


@dataclass(frozen=True)
class DocumentAssessment:
    fields: tuple[FieldAssessment, ...]
    checks: tuple[Check, ...]

    def confidences(self, model: ConfidenceModel) -> dict[str, float]:
        return {f.name: model.probability(f.evidence) for f in self.fields}


def _assess(
    answer: object,
    second: object,
    lines: Sequence[OcrLine],
    kinds: Mapping[str, FieldKind],
    checks: Sequence[Check],
) -> DocumentAssessment:
    readable = page_has_amounts(lines)
    signals = field_signals(checks, list(kinds))
    fields = []
    for name, kind in kinds.items():
        value = getattr(answer, name)
        normalised = normalize_field(kind, value)
        grounding = ground_value(kind, value, lines)
        evidence = FieldEvidence(
            field=name,
            present=normalised is not None,
            agrees=normalised == normalize_field(kind, getattr(second, name)),
            grounded=grounding is not None,
            validator=signals[name],
            page_readable=readable,
        )
        fields.append(FieldAssessment(name, kind, value, evidence, grounding))
    return DocumentAssessment(tuple(fields), tuple(checks))


def assess_receipt(
    answer: ReceiptExtraction, second: ReceiptExtraction, lines: Sequence[OcrLine]
) -> DocumentAssessment:
    return _assess(answer, second, lines, RECEIPT_KINDS, receipt_checks(answer))


def assess_freight_invoice(
    answer: FreightInvoiceExtraction, second: FreightInvoiceExtraction, lines: Sequence[OcrLine]
) -> DocumentAssessment:
    return _assess(answer, second, lines, FREIGHT_FIELDS, invoice_checks(answer))
