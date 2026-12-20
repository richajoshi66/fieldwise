"""Field confidence on the synthetic freight pack: fit on validation, report on test.

From ``apps/api`` (replay only: needs the recorded replies and committed OCR)::

    uv run python -m evals.freight.calibrate

The method is the receipt one (``evals.calibrate``) with the invoice's own
signals: grounding by field kind, and the invoice validators (check digit,
sums, Incoterms and charges, currency, date) in place of the receipt arithmetic.
"""

import argparse
import asyncio
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals import ocr
from evals.calibrate import (
    ANSWER_MODEL,
    CALIBRATION_DIR,
    SECOND_MODEL,
    FieldRecord,
    evaluate_confidence,
    write_outputs,
)
from evals.cassette import CassetteModel
from evals.freight import dataset
from evals.freight.run import InvoiceRun, evaluate
from evals.run import API_DIR, EVALS_DIR, Pacer, git_commit
from fieldwise.ai.catalog import ModelCatalog
from fieldwise.ai.gateway import ModelGateway
from fieldwise.core.settings import Settings
from fieldwise.pipeline.assess import assess_freight_invoice
from fieldwise.pipeline.extract import FREIGHT_PROMPT_VERSION

BENCHMARK = "freight"


def field_records(
    answers: Sequence[InvoiceRun], seconds: Sequence[InvoiceRun], ocr_dir: Path
) -> list[FieldRecord]:
    records = []
    for answer, second in zip(answers, seconds, strict=True):
        if answer.sample.id != second.sample.id:
            raise ValueError("readings are not aligned by document")
        lines = ocr.load_lines(ocr_dir, answer.sample.id)
        assessment = assess_freight_invoice(answer.extraction, second.extraction, lines)
        for field in assessment.fields:
            outcome = answer.score.fields[field.name]
            records.append(
                FieldRecord(
                    answer.sample.id, field.evidence, outcome in ("correct", "correctly_absent")
                )
            )
    return records


async def readings(split: str, cassettes: Path) -> tuple[list[InvoiceRun], ...]:
    settings = Settings()
    catalog = ModelCatalog.from_file(API_DIR / settings.model_catalog_path)
    cassette = CassetteModel(cassettes / dataset.dataset_key(split), "replay")
    gateway = ModelGateway(catalog, {"gemini": cassette})
    samples = list(dataset.load(split))
    no_wait = Pacer(0)
    return (
        await evaluate(samples, gateway, ANSWER_MODEL, 8, no_wait),
        await evaluate(samples, gateway, SECOND_MODEL, 8, no_wait),
    )


def build_confidence_result(args: argparse.Namespace) -> dict[str, Any]:
    dev_answers, dev_seconds = asyncio.run(readings("validation", args.cassettes))
    test_answers, test_seconds = asyncio.run(readings("test", args.cassettes))
    failed = [r.sample.id for r in (*dev_answers, *test_answers) if r.error]
    if failed:
        raise SystemExit(f"answer readings failed for {len(failed)} documents: {failed[:5]}")

    test_ocr = args.ocr / dataset.dataset_key("test")
    dev = field_records(dev_answers, dev_seconds, args.ocr / dataset.dataset_key("validation"))
    test = field_records(test_answers, test_seconds, test_ocr)

    version = f"{FREIGHT_PROMPT_VERSION}-{BENCHMARK}"
    model, measured = evaluate_confidence(
        dev, test, version=version, trained_on=f"{dataset.DATASET}:validation"
    )
    CALIBRATION_DIR.mkdir(parents=True, exist_ok=True)
    (CALIBRATION_DIR / f"{version}.json").write_text(model.to_json(), encoding="utf-8")

    return {
        "benchmark": BENCHMARK,
        "dataset": dataset.DATASET,
        "variant": None,
        "images": "printed and scanned at three strengths",
        "field_kind": "invoice fields",
        "document_type": "commercial_invoice",
        "fit_split": "validation",
        "report_split": "test",
        "answer_model": ANSWER_MODEL,
        "second_model": SECOND_MODEL,
        "ocr_engine": json.loads(next(test_ocr.glob("*.json")).read_text("utf-8"))["engine"],
        "commit": git_commit(),
        "date": datetime.now(UTC).date().isoformat(),
        **measured,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fit and evaluate field confidence on freight")
    parser.add_argument("--cassettes", type=Path, default=EVALS_DIR / "cassettes")
    parser.add_argument("--ocr", type=Path, default=ocr.OCR_DIR)
    parser.add_argument("--results", type=Path, default=EVALS_DIR / "results")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    write_outputs(build_confidence_result(args), args.results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
