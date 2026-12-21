"""Helpers that build and store test documents, and run the migrations."""

import asyncio
from decimal import Decimal
from pathlib import Path

from alembic.config import Config
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from fieldwise.pipeline.assess import DocumentAssessment, FieldAssessment
from fieldwise.pipeline.confidence import FieldEvidence
from fieldwise.pipeline.ground import Grounding
from fieldwise.pipeline.page import Box
from fieldwise.pipeline.validators.arithmetic import Check
from fieldwise.store.workflow import ProcessedDocument, ensure_policy, save_processed

API_ROOT = Path(__file__).resolve().parents[2]
CONFIDENCE_MODEL = "receipt_v1-cord-mild"


def alembic_config(url: str) -> Config:
    """A config without the ini file, so migrations do not reconfigure test logging."""
    config = Config()
    config.set_main_option("script_location", str(API_ROOT / "migrations"))
    config.attributes["url"] = url
    return config


def _grounding(index: int) -> Grounding | None:
    if index % 2:
        return None
    box = Box(0.1, 0.1 * index, 0.5, 0.1 * index + 0.05)
    return Grounding(line_index=index, box=box, ocr_score=0.98, occurrences=1)


def processed(
    reference: str,
    confidences: dict[str, float],
    *,
    values: dict[str, str | None] | None = None,
    answer_keys: dict[str, list[str]] | None = None,
) -> ProcessedDocument:
    """A receipt with one amount field per entry of ``confidences``, in that order.

    Every second field (the first, third, ...) is grounded on the page.
    """
    values = values or {}
    fields = tuple(
        FieldAssessment(
            name=name,
            kind="amount",
            value=values.get(name, "10.00"),
            evidence=FieldEvidence(
                field=name, present=True, agrees=True, grounded=index % 2 == 0, validator="pass"
            ),
            grounding=_grounding(index),
        )
        for index, name in enumerate(confidences)
    )
    return ProcessedDocument(
        document_type="receipt",
        source="test",
        reference=reference,
        image_key=f"pages/{reference.lower().replace(' ', '-')}.jpg",
        image=reference.encode(),
        page_width=600,
        page_height=900,
        model="extract.fast",
        confidence_model=CONFIDENCE_MODEL,
        assessment=DocumentAssessment(
            fields, (Check("total_from_subtotal", ("subtotal_price", "total_price"), "pass"),)
        ),
        confidences=confidences,
        items=[{"name": "Coffee", "quantity": "1", "price": "10.00"}],
        answer_keys=answer_keys,
    )


async def store(
    session: AsyncSession, *documents: ProcessedDocument, threshold: str = "0.9"
) -> list[str]:
    """Save documents under a receipt policy with ``threshold``; return their ids."""
    policy = await ensure_policy(
        session, "receipt", CONFIDENCE_MODEL, Decimal("0.98"), Decimal(threshold)
    )
    ids = []
    for document in documents:
        saved = await save_processed(session, document, policy.threshold)
        if saved is None:
            raise AssertionError(f"{document.reference} was stored before")
        ids.append(str(saved))
    await session.commit()
    return ids


def seed(url: str, *documents: ProcessedDocument, threshold: str = "0.9") -> list[str]:
    """``store`` for synchronous tests, on its own engine and event loop."""

    async def run() -> list[str]:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                return await store(session, *documents, threshold=threshold)
        finally:
            await engine.dispose()

    return asyncio.run(run())
