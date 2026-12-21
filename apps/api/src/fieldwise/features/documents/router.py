"""``/v1/documents``: uploads, the queue, one document with its fields, and its page image."""

import hashlib
import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from fieldwise.core.auth import Admin
from fieldwise.core.db import Session
from fieldwise.core.errors import AppError
from fieldwise.core.settings import Settings
from fieldwise.jobs.queue import enqueue
from fieldwise.pipeline.document_types import ANSWER_MODEL, DOCUMENT_TYPES, scoring_for
from fieldwise.pipeline.upload import UnsupportedImageError, prepare_page
from fieldwise.store.files import FileStore
from fieldwise.store.tables import Document, Field, Job, Policy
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


class UploadTooLargeError(AppError):
    status_code = 413
    code = "upload_too_large"


class UnsupportedUploadError(AppError):
    status_code = 415
    code = "unsupported_image"


class DocumentTypeUnavailableError(AppError):
    status_code = 422
    code = "document_type_unavailable"


DocumentTypeName = Literal["receipt", "commercial_invoice"]
DocumentStatus = Literal["received", "processing", "needs_review", "completed", "failed"]


class UploadResult(BaseModel):
    id: uuid.UUID
    status: str
    duplicate: bool
    url: str


class JobView(BaseModel):
    status: Literal["queued", "running", "succeeded", "failed"]
    attempts: int
    max_attempts: int
    next_attempt_at: datetime | None
    # The kind of the last failure (``RateLimitedError``...), never its message.
    last_error: str | None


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
    job: JobView | None


def _reference(filename: str | None) -> str:
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", filename or "").strip()
    stem = re.sub(r"\s+", " ", stem)[:80]
    return stem or "Upload"


@router.post(
    "",
    status_code=202,
    responses={200: {"description": "The same file was uploaded before"}},
)
async def upload_document(
    _: Admin,
    session: Session,
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File(description="A JPEG, PNG or WebP image of one page")],
    document_type: Annotated[DocumentTypeName, Form()],
) -> UploadResult:
    """Store a page and queue it for reading. Poll the document until it leaves
    ``received`` and ``processing``, or subscribe to ``document.processed``."""
    settings: Settings = request.app.state.settings
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise UploadTooLargeError(f"Uploads are limited to {settings.max_upload_bytes} bytes.")
    if scoring_for(document_type) is None:
        raise DocumentTypeUnavailableError(
            f"{document_type} has no fitted confidence model yet, so it cannot be processed."
        )
    sha256 = hashlib.sha256(data).hexdigest()
    existing = await session.scalar(select(Document).where(Document.sha256 == sha256))
    if existing is not None:
        response.status_code = 200
        return _upload_result(existing, duplicate=True)
    try:
        page = prepare_page(data)
    except UnsupportedImageError:
        raise UnsupportedUploadError("Upload a JPEG, PNG or WebP image of one page.") from None
    document_id = uuid.uuid4()
    document = Document(
        id=document_id,
        sha256=sha256,
        document_type=document_type,
        status="received",
        source="upload",
        reference=_reference(file.filename),
        image_key=f"uploads/{document_id}.jpg",
        page_width=page.width,
        page_height=page.height,
        model=ANSWER_MODEL,
        confidence_model=DOCUMENT_TYPES[document_type].confidence_model,
        items=[],
        checks=[],
    )
    store: FileStore = request.app.state.files
    await store.put(document.image_key, page.jpeg)
    session.add(document)
    try:
        await session.flush()
        enqueue(session, document_id)
        await session.commit()
    except IntegrityError:  # pragma: no cover - the same file, uploaded twice at once
        await session.rollback()
        await store.delete(document.image_key)
        winner = await session.scalar(select(Document).where(Document.sha256 == sha256))
        if winner is None:
            raise
        response.status_code = 200
        return _upload_result(winner, duplicate=True)
    response.headers["Location"] = f"/v1/documents/{document_id}"
    return _upload_result(document, duplicate=False)


def _upload_result(document: Document, *, duplicate: bool) -> UploadResult:
    return UploadResult(
        id=document.id,
        status=document.status,
        duplicate=duplicate,
        url=f"/v1/documents/{document.id}",
    )


@router.get("")
async def list_documents(
    session: Session,
    status: Annotated[DocumentStatus | None, Query()] = None,
    document_type: Annotated[DocumentTypeName | None, Query()] = None,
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
    job = await session.scalar(
        select(Job).where(Job.document_id == document_id).order_by(Job.created_at.desc()).limit(1)
    )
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
        job=_job_view(job) if job is not None else None,
    )


def _job_view(job: Job) -> JobView:
    return JobView(
        status=job.status,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        next_attempt_at=job.run_after if job.status in ("queued", "running") else None,
        last_error=job.last_error.split(":", 1)[0] if job.last_error else None,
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
    data = await store.get(document.image_key) if document is not None and number == 1 else None
    if data is None:
        raise DocumentNotFoundError("No such page.")
    # The image never changes for a given document id.
    return Response(
        data,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )
