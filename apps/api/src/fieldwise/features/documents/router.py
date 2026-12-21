"""``/v1/documents``: the queue, one document with its fields, and its page image."""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select

from fieldwise.core.db import Session
from fieldwise.core.errors import AppError
from fieldwise.store.files import FileStore
from fieldwise.store.tables import Document, Field, Policy
from fieldwise.store.views import (
    DocumentSummary,
    FieldView,
    document_summary,
    field_view,
    summary_from_row,
    summary_query,
)

router = APIRouter(prefix="/v1/documents", tags=["documents"])


class DocumentNotFoundError(AppError):
    status_code = 404
    code = "document_not_found"


class DocumentPage(BaseModel):
    items: list[DocumentSummary]
    total: int


class Page(BaseModel):
    number: int
    width: int
    height: int
    image_url: str


class Check(BaseModel):
    name: str
    fields: list[str]
    status: Literal["pass", "fail", "skip"]


class DocumentDetail(DocumentSummary):
    model: str
    confidence_model: str
    threshold: float | None
    target_accuracy: float | None
    page: Page
    fields: list[FieldView]
    items: list[dict[str, Any]]
    checks: list[Check]


@router.get("")
async def list_documents(
    session: Session,
    status: Annotated[Literal["needs_review", "completed"] | None, Query()] = None,
    document_type: Annotated[Literal["receipt", "commercial_invoice"] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentPage:
    filters = []
    if status is not None:
        filters.append(Document.status == status)
    if document_type is not None:
        filters.append(Document.document_type == document_type)
    total = await session.scalar(select(func.count(Document.id)).where(*filters)) or 0
    # Most urgent first: documents with the least confident field lead the queue.
    rows = await session.execute(
        summary_query()
        .where(*filters)
        .order_by(Document.status.desc(), func.min(Field.confidence), Document.reference)
        .limit(limit)
        .offset(offset)
    )
    return DocumentPage(items=[summary_from_row(r) for r in rows], total=total)


@router.get("/{document_id}")
async def get_document(document_id: uuid.UUID, session: Session) -> DocumentDetail:
    summary = await document_summary(session, document_id)
    document = await session.get(Document, document_id)
    if summary is None or document is None:
        raise DocumentNotFoundError("No document with that id.")
    fields = await session.scalars(
        select(Field).where(Field.document_id == document_id).order_by(Field.position)
    )
    policy = await session.get(Policy, document.document_type)
    return DocumentDetail(
        **summary.model_dump(),
        model=document.model,
        confidence_model=document.confidence_model,
        threshold=float(policy.threshold) if policy else None,
        target_accuracy=float(policy.target_accuracy) if policy else None,
        page=Page(
            number=1,
            width=document.page_width,
            height=document.page_height,
            image_url=f"/v1/documents/{document_id}/pages/1/image",
        ),
        fields=[field_view(f) for f in fields],
        items=document.items,
        checks=[Check.model_validate(c) for c in document.checks],
    )


@router.get(
    "/{document_id}/pages/{number}/image",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
async def page_image(
    document_id: uuid.UUID, number: int, session: Session, request: Request
) -> Response:
    document = await session.get(Document, document_id)
    store: FileStore = request.app.state.files
    data = store.get(document.image_key) if document is not None and number == 1 else None
    if data is None:
        raise DocumentNotFoundError("No such page.")
    # The image never changes for a given document id.
    return Response(
        data,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )
