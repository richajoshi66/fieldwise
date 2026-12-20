"""Storing processed documents and moving fields between states, on a real database."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fieldwise.store.tables import Document, Field
from fieldwise.store.workflow import (
    apply_threshold,
    ensure_policy,
    refresh_document_status,
    save_processed,
)
from tests.db.factories import CONFIDENCE_MODEL, processed, store


async def _statuses(session: AsyncSession) -> dict[str, str]:
    fields = await session.scalars(select(Field).order_by(Field.position))
    return {f.name: f.status for f in fields}


async def test_saved_fields_are_decided_by_the_threshold(session: AsyncSession) -> None:
    [document_id] = await store(
        session, processed("Receipt 1", {"total_price": 0.95, "tax_price": 0.42})
    )
    assert await _statuses(session) == {"total_price": "auto_accepted", "tax_price": "needs_review"}
    document = await session.get(Document, document_id)
    assert document is not None
    assert document.status == "needs_review"
    assert document.checks == [
        {
            "name": "total_from_subtotal",
            "fields": ["subtotal_price", "total_price"],
            "status": "pass",
        }
    ]


async def test_a_document_with_every_field_accepted_is_completed(session: AsyncSession) -> None:
    [document_id] = await store(session, processed("Receipt 1", {"total_price": 0.99}))
    document = await session.get(Document, document_id)
    assert document is not None
    assert document.status == "completed"


async def test_confidence_is_compared_at_four_decimal_places(session: AsyncSession) -> None:
    # 0.89996 rounds to 0.9000 when stored, so it meets a 0.9 threshold.
    await store(session, processed("Receipt 1", {"total_price": 0.89996}))
    assert await _statuses(session) == {"total_price": "auto_accepted"}


async def test_the_same_file_is_stored_only_once(session: AsyncSession) -> None:
    await store(session, processed("Receipt 1", {"total_price": 0.95}))
    again = await save_processed(session, processed("Receipt 1", {"total_price": 0.95}), Decimal(1))
    assert again is None


async def test_provenance_keeps_the_box_only_for_grounded_fields(session: AsyncSession) -> None:
    await store(session, processed("Receipt 1", {"total_price": 0.95, "tax_price": 0.95}))
    fields = {f.name: f for f in await session.scalars(select(Field))}
    assert fields["total_price"].provenance == {
        "box": [0.1, 0.0, 0.5, 0.05],
        "ocr_score": 0.98,
        "occurrences": 1,
    }
    assert fields["tax_price"].provenance is None


async def test_a_new_threshold_re_decides_only_unreviewed_fields(session: AsyncSession) -> None:
    [document_id] = await store(
        session, processed("Receipt 1", {"total_price": 0.95, "tax_price": 0.6, "cash_price": 0.5})
    )
    cash = await session.scalar(select(Field).where(Field.name == "cash_price"))
    assert cash is not None
    cash.status = "confirmed"
    await session.commit()

    await apply_threshold(session, "receipt", Decimal("0.55"))
    await session.commit()
    assert await _statuses(session) == {
        "total_price": "auto_accepted",
        "tax_price": "auto_accepted",
        "cash_price": "confirmed",
    }
    document = await session.get(Document, document_id, populate_existing=True)
    assert document is not None
    assert document.status == "completed"

    await apply_threshold(session, "receipt", Decimal("0.99"))
    await session.commit()
    assert await _statuses(session) == {
        "total_price": "needs_review",
        "tax_price": "needs_review",
        "cash_price": "confirmed",
    }


async def test_document_status_follows_its_fields(session: AsyncSession) -> None:
    [document_id] = await store(session, processed("Receipt 1", {"total_price": 0.4}))
    field = await session.scalar(select(Field))
    assert field is not None
    assert await refresh_document_status(session, field.document_id) == "needs_review"
    field.status = "corrected"
    await session.flush()
    assert await refresh_document_status(session, field.document_id) == "completed"
    assert str(field.document_id) == document_id


async def test_an_existing_policy_is_kept(session: AsyncSession) -> None:
    first = await ensure_policy(session, "receipt", CONFIDENCE_MODEL, Decimal("0.98"), Decimal(1))
    second = await ensure_policy(session, "receipt", "other", Decimal("0.9"), Decimal("0.5"))
    assert second is first
    assert second.confidence_model == CONFIDENCE_MODEL
