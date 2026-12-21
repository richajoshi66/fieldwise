"""Read models shared by the API features: how a document or field is shown."""

import uuid
from datetime import datetime
from typing import Any, Literal, cast

from pydantic import BaseModel
from sqlalchemy import Integer, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from fieldwise.pipeline import freight, receipt
from fieldwise.pipeline.freight import FieldKind, normalize_field
from fieldwise.store.tables import Document, Field

LABELS = {**receipt.LABELS, **freight.LABELS}


class Signals(BaseModel):
    present: bool
    agrees: bool
    grounded: bool
    validator: Literal["pass", "fail", "none"]
    page_readable: bool


class Provenance(BaseModel):
    box: tuple[float, float, float, float]
    ocr_score: float
    occurrences: int


class FieldView(BaseModel):
    name: str
    label: str
    kind: str
    value: str | None
    extracted_value: str | None
    confidence: float
    status: Literal["auto_accepted", "needs_review", "confirmed", "corrected"]
    version: int
    signals: Signals
    provenance: Provenance | None
    answer_key: list[str] | None
    matches_answer_key: bool | None


class DocumentSummary(BaseModel):
    id: uuid.UUID
    reference: str
    document_type: str
    status: str
    source: str
    created_at: datetime
    fields_total: int
    auto_accepted: int
    needs_review: int
    confirmed: int
    corrected: int
    lowest_confidence: float


def matches(kind: str, value: str | None, answer_key: list[str] | None) -> bool | None:
    if answer_key is None:
        return None
    typed = cast(FieldKind, kind)
    expected = {v for v in (normalize_field(typed, a) for a in answer_key) if v is not None}
    found = normalize_field(typed, value)
    return found is None if not expected else found in expected


def field_view(field: Field) -> FieldView:
    return FieldView(
        name=field.name,
        label=LABELS.get(field.name, field.name),
        kind=field.kind,
        value=field.value,
        extracted_value=field.extracted_value,
        confidence=float(field.confidence),
        status=field.status,
        version=field.version,
        signals=Signals.model_validate(field.signals),
        provenance=Provenance.model_validate(field.provenance) if field.provenance else None,
        answer_key=field.answer_key,
        matches_answer_key=matches(field.kind, field.value, field.answer_key),
    )


def _count(status: str) -> Any:
    return func.coalesce(func.sum(func.cast(Field.status == status, Integer)), 0)


def summary_query() -> Any:
    return (
        select(
            Document,
            func.count(Field.id).label("fields_total"),
            _count("auto_accepted").label("auto_accepted"),
            _count("needs_review").label("needs_review"),
            _count("confirmed").label("confirmed"),
            _count("corrected").label("corrected"),
            func.coalesce(func.min(Field.confidence), 0).label("lowest_confidence"),
        )
        .outerjoin(Field, Field.document_id == Document.id)
        .group_by(Document.id)
    )


def summary_from_row(row: Any) -> DocumentSummary:
    document: Document = row[0]
    return DocumentSummary(
        id=document.id,
        reference=document.reference,
        document_type=document.document_type,
        status=document.status,
        source=document.source,
        created_at=document.created_at,
        fields_total=row.fields_total,
        auto_accepted=row.auto_accepted,
        needs_review=row.needs_review,
        confirmed=row.confirmed,
        corrected=row.corrected,
        lowest_confidence=float(row.lowest_confidence),
    )


async def document_summary(session: AsyncSession, document_id: uuid.UUID) -> DocumentSummary | None:
    row = (await session.execute(summary_query().where(Document.id == document_id))).first()
    return summary_from_row(row) if row else None
