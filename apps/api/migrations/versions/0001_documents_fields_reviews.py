"""Documents, fields, reviews and policies.

Revision ID: 0001
Revises:
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("document_type", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("reference", sa.Text(), nullable=False),
        sa.Column("image_key", sa.Text(), nullable=False),
        sa.Column("page_width", sa.Integer(), nullable=False),
        sa.Column("page_height", sa.Integer(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("confidence_model", sa.Text(), nullable=False),
        sa.Column("items", postgresql.JSONB(), nullable=False),
        sa.Column("checks", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint(
            "document_type IN ('receipt', 'commercial_invoice')", name="document_type_known"
        ),
        sa.CheckConstraint(
            "status IN ('received', 'processing', 'needs_review', 'completed', 'failed')",
            name="document_status_known",
        ),
    )
    op.create_index("documents_status_idx", "documents", ["status", "created_at"])
    op.create_table(
        "fields",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "document_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), nullable=True),
        sa.Column("extracted_value", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("signals", postgresql.JSONB(), nullable=False),
        sa.Column("provenance", postgresql.JSONB(), nullable=True),
        sa.Column("answer_key", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.UniqueConstraint("document_id", "name", name="fields_document_name_key"),
        sa.CheckConstraint(
            "status IN ('auto_accepted', 'needs_review', 'confirmed', 'corrected')",
            name="field_status_known",
        ),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_is_probability"),
        sa.CheckConstraint("version >= 1", name="version_positive"),
    )
    op.create_index("ix_fields_document_id", "fields", ["document_id"])
    # The review queue reads pending fields, least confident first.
    op.create_index(
        "fields_review_queue_idx",
        "fields",
        ["confidence"],
        postgresql_where=sa.text("status = 'needs_review'"),
    )
    op.create_table(
        "reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "field_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("fields.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("before_value", sa.Text(), nullable=True),
        sa.Column("after_value", sa.Text(), nullable=True),
        sa.Column("seconds_spent", sa.Numeric(7, 1), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint("action IN ('confirm', 'correct')", name="review_action_known"),
    )
    op.create_index("ix_reviews_field_id", "reviews", ["field_id"])
    op.create_table(
        "policies",
        sa.Column("document_type", sa.Text(), primary_key=True),
        sa.Column("confidence_model", sa.Text(), nullable=False),
        sa.Column("target_accuracy", sa.Numeric(6, 5), nullable=False),
        sa.Column("threshold", sa.Numeric(5, 4), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.CheckConstraint(
            "document_type IN ('receipt', 'commercial_invoice')", name="policy_type_known"
        ),
        sa.CheckConstraint(
            "target_accuracy > 0 AND target_accuracy < 1", name="target_is_probability"
        ),
    )


def downgrade() -> None:
    op.drop_table("policies")
    op.drop_table("reviews")
    op.drop_table("fields")
    op.drop_table("documents")
