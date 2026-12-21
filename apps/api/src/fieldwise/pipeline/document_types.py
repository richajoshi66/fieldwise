"""The document types the service can process, and what each one needs.

Each type names its prompt, its fields and the confidence model the service
uses for it. The confidence models are the ones fitted on evaluation data and
committed under ``pipeline/calibration``; ``evals.seed_demo`` uses the same
names, so demo documents and uploaded documents are scored the same way.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from fieldwise.pipeline import freight, receipt
from fieldwise.pipeline.assess import RECEIPT_KINDS
from fieldwise.pipeline.confidence import ConfidenceModel, load_confidence_model
from fieldwise.pipeline.extract import FREIGHT_PROMPT_VERSION, PROMPT_VERSION
from fieldwise.pipeline.freight import FREIGHT_FIELDS, FieldKind
from fieldwise.pipeline.policy import OperatingCurve, load_operating_curve

# The two readings: the answer, and an independent sample whose agreement with it
# is a confidence signal (self-consistency).
ANSWER_MODEL = "extract.fast"
SAMPLE_MODEL = "extract.fast.sample"
DEFAULT_TARGET = 0.98


@dataclass(frozen=True)
class DocumentType:
    name: str
    label: str
    prompt_version: str
    confidence_model: str
    fields: Mapping[str, FieldKind]
    labels: Mapping[str, str]


DOCUMENT_TYPES: Mapping[str, DocumentType] = {
    "receipt": DocumentType(
        name="receipt",
        label="Receipt",
        prompt_version=PROMPT_VERSION,
        confidence_model="receipt_v1-cord-mild",
        fields=RECEIPT_KINDS,
        labels=receipt.LABELS,
    ),
    "commercial_invoice": DocumentType(
        name="commercial_invoice",
        label="Commercial invoice",
        prompt_version=FREIGHT_PROMPT_VERSION,
        confidence_model="freight_invoice_v1-freight",
        fields=FREIGHT_FIELDS,
        labels=freight.LABELS,
    ),
}


@dataclass(frozen=True)
class Scoring:
    """What turns evidence into a decision for one document type."""

    model: ConfidenceModel
    curve: OperatingCurve


def scoring_for(document_type: str) -> Scoring | None:
    """The fitted confidence model and its operating curve, or ``None`` if not fitted yet."""
    version = DOCUMENT_TYPES[document_type].confidence_model
    try:
        return Scoring(load_confidence_model(version), load_operating_curve(version))
    except FileNotFoundError:
        return None
