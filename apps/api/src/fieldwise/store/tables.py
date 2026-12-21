"""The tables. Schema changes are Alembic migrations in ``migrations/``; these
classes must match them (``tests/db/test_migrations.py`` checks that they do).

documents   one per processed file; the page image lives in storage, not here
fields      one per extracted field, with its confidence and review state
reviews     every confirm or correction a reviewer made, for the audit trail
policies    per document type: the accuracy target and the threshold it implies
page_images page images, when they are kept in the database (``FIELDWISE_FILE_STORE``)
jobs        processing work for uploaded documents, shared by any number of workers
webhooks    subscriptions: where to send which events, and the signing secret
webhook_deliveries  the outbox: one row per event per subscription, retried until delivered
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from fieldwise.core.db import Base

DOCUMENT_TYPES = ("receipt", "commercial_invoice")
DOCUMENT_STATUSES = ("received", "processing", "needs_review", "completed", "failed")
FIELD_STATUSES = ("auto_accepted", "needs_review", "confirmed", "corrected")
REVIEW_ACTIONS = ("confirm", "correct")


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(_one_of("document_type", DOCUMENT_TYPES), name="document_type_known"),
        CheckConstraint(_one_of("status", DOCUMENT_STATUSES), name="document_status_known"),
        Index("documents_status_idx", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    document_type: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)  # "upload", or the evaluation split it came from
    reference: Mapped[str] = mapped_column(Text)  # a human-readable name
    image_key: Mapped[str] = mapped_column(Text)
    page_width: Mapped[int] = mapped_column(Integer)
    page_height: Mapped[int] = mapped_column(Integer)
    model: Mapped[str] = mapped_column(Text)
    confidence_model: Mapped[str] = mapped_column(Text)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Field(Base):
    __tablename__ = "fields"
    __table_args__ = (
        UniqueConstraint("document_id", "name", name="fields_document_name_key"),
        CheckConstraint(_one_of("status", FIELD_STATUSES), name="field_status_known"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_is_probability"),
        CheckConstraint("version >= 1", name="version_positive"),
        Index(
            "fields_review_queue_idx",
            "confidence",
            postgresql_where=text("status = 'needs_review'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    value: Mapped[str | None] = mapped_column(Text)
    extracted_value: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    status: Mapped[str] = mapped_column(Text)
    signals: Mapped[dict[str, Any]] = mapped_column(JSONB)
    provenance: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Only for documents taken from an evaluation set: what the field should say.
    answer_key: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint(_one_of("action", REVIEW_ACTIONS), name="review_action_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    field_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("fields.id", ondelete="CASCADE"), index=True
    )
    action: Mapped[str] = mapped_column(Text)
    before_value: Mapped[str | None] = mapped_column(Text)
    after_value: Mapped[str | None] = mapped_column(Text)
    seconds_spent: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Policy(Base):
    __tablename__ = "policies"
    __table_args__ = (
        CheckConstraint(_one_of("document_type", DOCUMENT_TYPES), name="policy_type_known"),
        CheckConstraint(
            "target_accuracy > 0 AND target_accuracy < 1", name="target_is_probability"
        ),
    )

    document_type: Mapped[str] = mapped_column(Text, primary_key=True)
    confidence_model: Mapped[str] = mapped_column(Text)
    target_accuracy: Mapped[Decimal] = mapped_column(Numeric(6, 5))
    threshold: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


JOB_KINDS = ("process_document",)
JOB_STATUSES = ("queued", "running", "succeeded", "failed")
WEBHOOK_EVENTS = ("document.processed", "document.completed", "document.failed")
DELIVERY_STATUSES = ("pending", "delivered", "failed")


class Job(Base):
    """Work done outside a request. Claimed with ``FOR UPDATE SKIP LOCKED``, so any
    number of workers can share the table without taking the same job twice.

    A claimed job is ``running`` with ``run_after`` pushed forward by a lease; if
    its worker dies, the lease runs out and another worker takes the job again.
    """

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(_one_of("kind", JOB_KINDS), name="job_kind_known"),
        CheckConstraint(_one_of("status", JOB_STATUSES), name="job_status_known"),
        Index(
            "jobs_due_idx",
            "run_after",
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(Text)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(Text, default="queued", server_default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, server_default="5")
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Webhook(Base):
    __tablename__ = "webhooks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    url: Mapped[str] = mapped_column(Text)
    # Needed in clear to sign deliveries; shown to its creator once.
    secret: Mapped[str] = mapped_column(Text)
    events: Mapped[list[str]] = mapped_column(ARRAY(Text))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebhookDelivery(Base):
    """The outbox: written in the same transaction as the change it reports."""

    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        CheckConstraint(_one_of("status", DELIVERY_STATUSES), name="delivery_status_known"),
        Index(
            "webhook_deliveries_due_idx",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    webhook_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("webhooks.id", ondelete="CASCADE"), index=True
    )
    event: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, default="pending", server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_status_code: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PageImage(Base):
    __tablename__ = "page_images"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
