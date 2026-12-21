"""Read one page end to end: two model readings, OCR, assessment, confidence.

The evaluation scripts run the same steps over a dataset; this runs them for one
uploaded page. Nothing here touches the database: the caller stores the result.
"""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from fieldwise.ai.gateway import ModelGateway
from fieldwise.ai.port import ImagePart
from fieldwise.pipeline.assess import DocumentAssessment, assess_freight_invoice, assess_receipt
from fieldwise.pipeline.confidence import ConfidenceModel
from fieldwise.pipeline.document_types import ANSWER_MODEL, SAMPLE_MODEL
from fieldwise.pipeline.extract import extract_freight_invoice, extract_receipt
from fieldwise.pipeline.ocr import OcrEngine


@dataclass(frozen=True)
class Reading:
    assessment: DocumentAssessment
    confidences: Mapping[str, float]
    items: Sequence[dict[str, Any]]
    model: str


async def read_document(
    gateway: ModelGateway,
    ocr: OcrEngine,
    document_type: str,
    image_jpeg: bytes,
    confidence_model: ConfidenceModel,
) -> Reading:
    image = ImagePart(image_jpeg, "image/jpeg")
    lines = await ocr.read(image_jpeg)
    if document_type == "receipt":
        answer, second = await asyncio.gather(
            extract_receipt(gateway, ANSWER_MODEL, image),
            extract_receipt(gateway, SAMPLE_MODEL, image),
        )
        assessment = assess_receipt(answer.extraction, second.extraction, lines)
        items = [item.model_dump() for item in answer.extraction.items]
    else:
        invoice, sample = await asyncio.gather(
            extract_freight_invoice(gateway, ANSWER_MODEL, image),
            extract_freight_invoice(gateway, SAMPLE_MODEL, image),
        )
        assessment = assess_freight_invoice(invoice.extraction, sample.extraction, lines)
        items = [item.model_dump() for item in invoice.extraction.items]
    return Reading(assessment, assessment.confidences(confidence_model), items, ANSWER_MODEL)
