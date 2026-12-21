"""The rules that move documents and fields between states, and the writes that apply them.

A field is ``auto_accepted`` when its confidence reaches the threshold of its
document type's policy, otherwise ``needs_review``. A person may then
``confirm`` or ``correct`` it; those states are final and no policy change
touches them. A document ``needs_review`` while any of its fields does, and is
``completed`` otherwise.
"""

import hashlib
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import case, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from fieldwise.pipeline.assess import DocumentAssessment, FieldAssessment
from fieldwise.store.events import emit
from fieldwise.store.tables import Document, Field, Policy

PENDING = ("auto_accepted", "needs_review")
FINAL = ("confirmed", "corrected")


def field_status(confidence: float | Decimal, threshold: float | Decimal) -> str:
    return (
        "auto_accepted" if Decimal(str(confidence)) >= Decimal(str(threshold)) else "needs_review"
    )


def document_status(field_statuses: Iterable[str]) -> str:
    return "needs_review" if "needs_review" in set(field_statuses) else "completed"


def rounded(value: float) -> Decimal:
    """Confidences and thresholds are stored to four places; compare them that way too."""
    return Decimal(str(round(value, 4)))


async def refresh_document_status(session: AsyncSession, document_id: uuid.UUID) -> str:
    """Recompute a document's status after a review; announce it when it completes."""
    pending = await session.scalar(
        select(exists().where(Field.document_id == document_id, Field.status == "needs_review"))
    )
    status = "needs_review" if pending else "completed"
    document = await session.get_one(Document, document_id)
    if document.status != status:
        document.status = status
        await session.flush()
        if status == "completed":
            await emit(session, "document.completed", document)
    return status


async def apply_threshold(session: AsyncSession, document_type: str, threshold: Decimal) -> None:
    """Re-decide every field nobody has reviewed yet, then every document's status.

    Documents that this change completes are announced like any other completion.
    """
    of_type = select(Document.id).where(Document.document_type == document_type)
    await session.execute(
        update(Field)
        .where(Field.document_id.in_(of_type), Field.status.in_(PENDING))
        .values(status=case((Field.confidence >= threshold, "auto_accepted"), else_="needs_review"))
    )
    was_open = set((await session.scalars(of_type.where(Document.status == "needs_review"))).all())
    pending = exists().where(Field.document_id == Document.id, Field.status == "needs_review")
    await session.execute(
        update(Document)
        .where(Document.document_type == document_type, Document.status.in_(
            ("needs_review", "completed")
        ))
        .values(status=case((pending, "needs_review"), else_="completed"))
        .execution_options(synchronize_session="fetch")
    )  # fmt: skip
    if was_open:
        completed = await session.scalars(
            select(Document)
            .where(Document.id.in_(was_open), Document.status == "completed")
            .execution_options(populate_existing=True)
        )
        for document in completed:
            await emit(session, "document.completed", document)


@dataclass(frozen=True)
class ProcessedDocument:
    """Everything known about a document once extraction and assessment are done."""

    document_type: str
    source: str
    reference: str
    image_key: str
    image: bytes
    page_width: int
    page_height: int
    model: str
    confidence_model: str
    assessment: DocumentAssessment
    confidences: Mapping[str, float]
    items: Sequence[dict[str, Any]]
    answer_keys: Mapping[str, Sequence[str]] | None = None


def _provenance(field: FieldAssessment) -> dict[str, Any] | None:
    if field.grounding is None:
        return None
    box = field.grounding.box
    return {
        "box": [box.x0, box.y0, box.x1, box.y1],
        "ocr_score": round(field.grounding.ocr_score, 4),
        "occurrences": field.grounding.occurrences,
    }


async def store_assessment(
    session: AsyncSession,
    document: Document,
    assessment: DocumentAssessment,
    confidences: Mapping[str, float],
    threshold: Decimal,
    items: Sequence[dict[str, Any]],
    answer_keys: Mapping[str, Sequence[str]] | None = None,
) -> None:
    """Write the assessed fields of a document that has none yet, and set its status."""
    statuses: list[str] = []
    for position, assessed in enumerate(assessment.fields):
        confidence = rounded(confidences[assessed.name])
        status = field_status(confidence, threshold)
        statuses.append(status)
        e = assessed.evidence
        session.add(
            Field(
                document_id=document.id,
                name=assessed.name,
                position=position,
                kind=assessed.kind,
                value=assessed.value,
                extracted_value=assessed.value,
                confidence=confidence,
                status=status,
                signals={
                    "present": e.present,
                    "agrees": e.agrees,
                    "grounded": e.grounded,
                    "validator": e.validator,
                    "page_readable": e.page_readable,
                },
                provenance=_provenance(assessed),
                answer_key=(
                    list(answer_keys.get(assessed.name, ())) if answer_keys is not None else None
                ),
                version=1,
            )
        )
    document.items = list(items)
    document.checks = [
        {"name": c.name, "fields": list(c.fields), "status": c.status} for c in assessment.checks
    ]
    document.status = document_status(statuses)
    await session.flush()


async def save_processed(
    session: AsyncSession, document: ProcessedDocument, threshold: Decimal
) -> uuid.UUID | None:
    """Store a processed document. ``None`` if the same file was stored before."""
    sha256 = hashlib.sha256(document.image).hexdigest()
    if await session.scalar(select(Document.id).where(Document.sha256 == sha256)):
        return None
    row = Document(
        sha256=sha256,
        document_type=document.document_type,
        status="processing",
        source=document.source,
        reference=document.reference,
        image_key=document.image_key,
        page_width=document.page_width,
        page_height=document.page_height,
        model=document.model,
        confidence_model=document.confidence_model,
        items=[],
        checks=[],
    )
    session.add(row)
    await session.flush()
    await store_assessment(
        session, row, document.assessment, document.confidences, threshold, document.items,
        document.answer_keys,
    )  # fmt: skip
    return row.id


async def ensure_policy(
    session: AsyncSession, document_type: str, confidence_model: str, target: Decimal,
    threshold: Decimal,
) -> Policy:  # fmt: skip
    policy = await session.get(Policy, document_type)
    if policy is None:
        policy = Policy(
            document_type=document_type,
            confidence_model=confidence_model,
            target_accuracy=target,
            threshold=threshold,
        )
        session.add(policy)
        await session.flush()
    return policy
