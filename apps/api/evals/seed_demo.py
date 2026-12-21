"""Fill the database with documents processed from recorded evaluation runs.

From ``apps/api``, with ``FIELDWISE_DATABASE_URL`` set (``scripts/dev_db.py``)::

    uv run alembic upgrade head
    uv run python -m evals.seed_demo

Every document comes from a test split, so its confidence comes from a model
fitted on a different split and is an honest estimate. The two readings and the
OCR are replayed from committed recordings: no API key, no cost, same result on
every machine. Each field keeps the dataset's answer key, so the workbench can
show how its automatic decisions compare with the truth.

Sources:
    receipts   CORD v2 test, degraded ("mild"); needs the dataset cache (downloaded once)
    freight    the synthetic freight test split, once its recordings are complete
"""

import argparse
import asyncio
import io
import sys
from collections.abc import Sequence
from decimal import Decimal

from PIL import Image

from evals import calibrate, cord, ocr
from evals.freight import calibrate as freight_calibrate
from evals.freight import dataset as freight_dataset
from evals.run import EVALS_DIR
from fieldwise.core.db import create_engine, make_sessionmaker
from fieldwise.core.settings import Settings
from fieldwise.pipeline.assess import assess_freight_invoice, assess_receipt
from fieldwise.pipeline.confidence import load_confidence_model
from fieldwise.pipeline.document_types import DEFAULT_TARGET, DOCUMENT_TYPES
from fieldwise.pipeline.policy import load_operating_curve
from fieldwise.store.files import make_file_store
from fieldwise.store.workflow import ProcessedDocument, ensure_policy, rounded, save_processed

# The service scores uploads with the same models (``fieldwise.pipeline.document_types``).
RECEIPT_MODEL = DOCUMENT_TYPES["receipt"].confidence_model
FREIGHT_MODEL = DOCUMENT_TYPES["commercial_invoice"].confidence_model


def _size(image: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(image)) as opened:
        return opened.size


async def receipts(limit: int | None) -> list[ProcessedDocument]:
    args = calibrate.parse_args(["--variant", "mild"])
    answers, seconds = await calibrate.readings("test", args)
    ocr_dir = args.ocr / cord.dataset_key("test", "mild")
    model = load_confidence_model(RECEIPT_MODEL)
    documents = []
    for answer, second in list(zip(answers, seconds, strict=True))[:limit]:
        if answer.error or second.error:
            continue
        assessment = assess_receipt(
            answer.extraction, second.extraction, ocr.load_lines(ocr_dir, answer.sample.id)
        )
        width, height = _size(answer.sample.image_jpeg)
        number = answer.sample.id.rsplit("-", 1)[-1]
        documents.append(
            ProcessedDocument(
                document_type="receipt",
                source="cord-test-mild",
                reference=f"Receipt {number}",
                image_key=f"pages/{answer.sample.id}.jpg",
                image=answer.sample.image_jpeg,
                page_width=width,
                page_height=height,
                model=calibrate.ANSWER_MODEL,
                confidence_model=RECEIPT_MODEL,
                assessment=assessment,
                confidences=assessment.confidences(model),
                items=[item.model_dump() for item in answer.extraction.items],
                answer_keys=dict(answer.sample.truth.amounts),
            )
        )
    return documents


async def freight(limit: int | None) -> list[ProcessedDocument]:
    try:
        model = load_confidence_model(FREIGHT_MODEL)
    except FileNotFoundError:
        print(
            "freight: no confidence model yet (test split not recorded); skipped", file=sys.stderr
        )
        return []
    answers, seconds = await freight_calibrate.readings("test", EVALS_DIR / "cassettes")
    ocr_dir = ocr.OCR_DIR / freight_dataset.dataset_key("test")
    documents = []
    for answer, second in list(zip(answers, seconds, strict=True))[:limit]:
        if answer.error or second.error:
            continue
        assessment = assess_freight_invoice(
            answer.extraction, second.extraction, ocr.load_lines(ocr_dir, answer.sample.id)
        )
        width, height = _size(answer.sample.image_jpeg)
        documents.append(
            ProcessedDocument(
                document_type="commercial_invoice",
                source="freight-synth-test",
                reference=f"Invoice {answer.sample.id.rsplit('-', 1)[-1]}",
                image_key=f"pages/{answer.sample.id}.jpg",
                image=answer.sample.image_jpeg,
                page_width=width,
                page_height=height,
                model=calibrate.ANSWER_MODEL,
                confidence_model=FREIGHT_MODEL,
                assessment=assessment,
                confidences=assessment.confidences(model),
                items=[item.model_dump() for item in answer.extraction.items],
                answer_keys=dict(answer.sample.truth),
            )
        )
    return documents


async def seed(sources: Sequence[str], limit: int | None) -> None:
    settings = Settings()
    engine = create_engine(settings)
    if engine is None:
        raise SystemExit("FIELDWISE_DATABASE_URL is not set")
    files = make_file_store(settings, make_sessionmaker(engine))
    loaders = {
        "receipts": (receipts, "receipt", RECEIPT_MODEL),
        "freight": (freight, "commercial_invoice", FREIGHT_MODEL),
    }
    try:
        async with make_sessionmaker(engine)() as session:
            for source in sources:
                loader, document_type, model_version = loaders[source]
                documents = await loader(limit)
                if not documents:
                    continue
                curve = load_operating_curve(model_version)
                threshold = curve.threshold_for(DEFAULT_TARGET)
                if threshold is None:
                    raise SystemExit(f"{model_version}: {DEFAULT_TARGET:.0%} is not reachable")
                policy = await ensure_policy(
                    session, document_type, model_version, Decimal(str(DEFAULT_TARGET)),
                    rounded(threshold),
                )  # fmt: skip
                added = 0
                for document in documents:
                    if await save_processed(session, document, policy.threshold) is not None:
                        await files.put(document.image_key, document.image)
                        added += 1
                await session.commit()
                print(f"{source}: {added} new of {len(documents)} documents", file=sys.stderr)
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed the demo database")
    parser.add_argument("--source", action="append", choices=["receipts", "freight"])
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args(argv)
    asyncio.run(seed(args.source or ["receipts", "freight"], args.limit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
