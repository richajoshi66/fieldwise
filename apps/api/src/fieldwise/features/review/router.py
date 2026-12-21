"""Review: confirm or correct one field; list the fields waiting for a person.

Two reviewers must not overwrite each other. Every field carries a version; a
change must send the version it was based on in ``If-Match`` and is applied
only if that is still the current version (one conditional ``UPDATE``, so the
check and the write cannot be separated). Otherwise the answer is ``412`` with
the field as it is now, so the client can show what changed.
"""

import uuid
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Header, Query, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, update

from fieldwise.core.db import Session
from fieldwise.core.errors import AppError
from fieldwise.store import tables
from fieldwise.store.views import LABELS, FieldView, field_view
from fieldwise.store.workflow import refresh_document_status

router = APIRouter(tags=["review"])


class FieldNotFoundError(AppError):
    status_code = 404
    code = "field_not_found"


class VersionRequiredError(AppError):
    status_code = 428
    code = "version_required"


class VersionConflictError(AppError):
    status_code = 412
    code = "version_conflict"

    def __init__(self, message: str, current: FieldView) -> None:
        super().__init__(message, {"current": current.model_dump(mode="json")})


class ReviewRequest(BaseModel):
    action: Literal["confirm", "correct"]
    value: str | None = Field(default=None, max_length=500)
    seconds_spent: float | None = Field(default=None, ge=0, le=86_400)

    @model_validator(mode="after")
    def correction_has_a_value(self) -> Self:
        if self.action == "correct" and "value" not in self.model_fields_set:
            raise ValueError("a correction needs a value (null for 'not printed')")
        return self


class ReviewResult(BaseModel):
    field: FieldView
    document_status: str


def _version(if_match: str | None) -> int:
    if if_match is None:
        raise VersionRequiredError("Send If-Match with the field version you reviewed.")
    try:
        return int(if_match.strip().removeprefix("W/").strip('"'))
    except ValueError:
        raise VersionRequiredError('If-Match must be a field version such as "3".') from None


async def _field(session: Session, document_id: uuid.UUID, name: str) -> tables.Field:
    field = await session.scalar(
        select(tables.Field).where(
            tables.Field.document_id == document_id, tables.Field.name == name
        )
    )
    if field is None:
        raise FieldNotFoundError("No such field on that document.")
    return field


@router.patch("/v1/documents/{document_id}/fields/{name}")
async def review_field(
    document_id: uuid.UUID,
    name: str,
    body: ReviewRequest,
    session: Session,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
) -> ReviewResult:
    expected = _version(if_match)
    field = await _field(session, document_id, name)
    before = field.value
    after = body.value if body.action == "correct" else before
    status = "corrected" if body.action == "correct" and after != before else "confirmed"

    changed = await session.execute(
        update(tables.Field)
        .where(tables.Field.id == field.id, tables.Field.version == expected)
        .values(value=after, status=status, version=tables.Field.version + 1)
        .returning(tables.Field.id)
    )
    if changed.first() is None:
        await session.rollback()
        current = await _field(session, document_id, name)
        raise VersionConflictError(
            f"This field changed since version {expected}; it is now version {current.version}.",
            field_view(current),
        )
    session.add(
        tables.Review(
            field_id=field.id,
            action=body.action,
            before_value=before,
            after_value=after,
            seconds_spent=body.seconds_spent,
        )
    )
    document_status = await refresh_document_status(session, document_id)
    await session.commit()
    await session.refresh(field)
    response.headers["ETag"] = f'"{field.version}"'
    return ReviewResult(field=field_view(field), document_status=document_status)


class QueueItem(BaseModel):
    document_id: uuid.UUID
    reference: str
    document_type: str
    field: str
    label: str
    value: str | None
    confidence: float


@router.get("/v1/review-queue")
async def review_queue(
    session: Session,
    document_type: Annotated[Literal["receipt", "commercial_invoice"] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[QueueItem]:
    query = (
        select(tables.Field, tables.Document)
        .join(tables.Document, tables.Document.id == tables.Field.document_id)
        .where(tables.Field.status == "needs_review")
        .order_by(tables.Field.confidence, tables.Document.reference, tables.Field.position)
        .limit(limit)
    )
    if document_type is not None:
        query = query.where(tables.Document.document_type == document_type)
    rows = await session.execute(query)
    return [
        QueueItem(
            document_id=document.id,
            reference=document.reference,
            document_type=document.document_type,
            field=field.name,
            label=LABELS.get(field.name, field.name),
            value=field.value,
            confidence=float(field.confidence),
        )
        for field, document in rows
    ]
