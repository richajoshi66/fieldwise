"""Fit the field-confidence model on CORD validation and measure it on CORD test.

From ``apps/api`` (replay only: needs the recorded replies and committed OCR)::

    uv run python -m evals.calibrate

Steps, for every amount field of every receipt:

1. Replay two readings: ``extract.fast`` (the answer) and ``extract.fast.sample``
   (a sampled second reading, for agreement).
2. Ground the answer in independent OCR and run the arithmetic validators.
3. Fit a logistic regression from those signals to "the field was right" on
   the validation split, and save it as the versioned confidence model.
4. Apply it unchanged to the test split. Pick thresholds on validation, report
   coverage, accuracy and straight-through rate on test.

Outputs, all committed:

    src/fieldwise/pipeline/calibration/<version>.json   the confidence model
    evals/results/confidence-cord.json                  metrics and curves
    evals/RESULTS.md                                    regenerated
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sklearn.linear_model import LogisticRegression

from evals import chart, cord, degrade, metrics, ocr, report
from evals.cassette import CassetteModel
from evals.run import API_DIR, EVALS_DIR, DocumentRun, Pacer, evaluate, git_commit
from fieldwise.ai.catalog import ModelCatalog
from fieldwise.ai.gateway import ModelGateway
from fieldwise.core.settings import Settings
from fieldwise.pipeline.confidence import (
    FEATURES,
    ConfidenceModel,
    FieldEvidence,
    feature_vector,
)
from fieldwise.pipeline.extract import PROMPT_VERSION
from fieldwise.pipeline.ground import ground_amount
from fieldwise.pipeline.normalize import normalize_amount
from fieldwise.pipeline.receipt import AMOUNT_FIELDS
from fieldwise.pipeline.validators.arithmetic import field_signals, receipt_checks

ANSWER_MODEL = "extract.fast"
SECOND_MODEL = "extract.fast.sample"
TARGETS = (0.95, 0.98, 0.99, 0.995)
CALIBRATION_DIR = API_DIR / "src/fieldwise/pipeline/calibration"


@dataclass(frozen=True)
class FieldRecord:
    document: str
    field: str
    evidence: FieldEvidence
    correct: bool


def field_records(
    answers: Sequence[DocumentRun], seconds: Sequence[DocumentRun], ocr_dir: Path
) -> list[FieldRecord]:
    records = []
    for answer, second in zip(answers, seconds, strict=True):
        if answer.sample.id != second.sample.id:
            raise ValueError("readings are not aligned by document")
        lines = ocr.load_lines(ocr_dir, answer.sample.id)
        signals = field_signals(receipt_checks(answer.extraction), AMOUNT_FIELDS)
        for name in AMOUNT_FIELDS:
            value = getattr(answer.extraction, name)
            evidence = FieldEvidence(
                present=normalize_amount(value) is not None,
                agrees=normalize_amount(value)
                == normalize_amount(getattr(second.extraction, name)),
                grounded=ground_amount(value, lines) is not None,
                validator=signals[name],
            )
            outcome = answer.score.fields[name]
            records.append(
                FieldRecord(
                    answer.sample.id, name, evidence, outcome in ("correct", "correctly_absent")
                )
            )
    return records


def fit(records: Sequence[FieldRecord], version: str, trained_on: str) -> ConfidenceModel:
    x = [feature_vector(r.evidence) for r in records]
    y = [int(r.correct) for r in records]
    regression = LogisticRegression(alpha=1.0, max_iter=1000).fit(x, y)
    return ConfidenceModel(
        version=version,
        intercept=float(regression.intercept_[0]),
        weights=tuple(float(w) for w in regression.coef_[0]),
        trained_on=trained_on,
    )


def signal_table(records: Sequence[FieldRecord]) -> list[dict[str, Any]]:
    """How often fields with each signal value were right: the raw evidence for the model."""
    groups: tuple[tuple[str, Callable[[FieldEvidence], bool]], ...] = (
        ("all fields", lambda _: True),
        ("value extracted", lambda e: e.present),
        ("no value extracted", lambda e: not e.present),
        ("readings agree", lambda e: e.agrees),
        ("readings disagree", lambda e: not e.agrees),
        ("extracted and grounded in OCR", lambda e: e.present and e.grounded),
        ("extracted, not found in OCR", lambda e: e.present and not e.grounded),
        ("a validator passed", lambda e: e.validator == "pass"),
        ("validators failed", lambda e: e.validator == "fail"),
    )
    rows = []
    for label, test in groups:
        members = [r for r in records if test(r.evidence)]
        rows.append(
            {
                "signal": label,
                "fields": len(members),
                "errors": sum(not r.correct for r in members),
                "accuracy": sum(r.correct for r in members) / len(members) if members else None,
            }
        )
    return rows


def operating_point(
    target: float,
    dev_conf: Sequence[float],
    dev_correct: Sequence[bool],
    test_records: Sequence[FieldRecord],
    test_conf: Sequence[float],
) -> dict[str, Any]:
    threshold = metrics.threshold_for_accuracy(dev_conf, dev_correct, target)
    if threshold is None:
        return {"target_accuracy": target, "threshold": None}
    accepted = [r for r, c in zip(test_records, test_conf, strict=True) if c >= threshold]
    right = sum(r.correct for r in accepted)
    low, high = metrics.wilson_interval(right, len(accepted))

    documents: dict[str, list[tuple[FieldRecord, float]]] = {}
    for record, conf in zip(test_records, test_conf, strict=True):
        documents.setdefault(record.document, []).append((record, conf))
    straight = [fs for fs in documents.values() if all(c >= threshold for _, c in fs)]
    return {
        "target_accuracy": target,
        "threshold": round(threshold, 4),
        "fields_accepted": len(accepted),
        "coverage": len(accepted) / len(test_records),
        "accepted_accuracy": right / len(accepted) if accepted else None,
        "accepted_accuracy_95ci": [low, high],
        "accepted_errors": len(accepted) - right,
        "straight_through_documents": len(straight),
        "straight_through_rate": len(straight) / len(documents),
        "straight_through_all_right": sum(all(r.correct for r, _ in fs) for fs in straight),
    }


def summarise(name: str, conf: Sequence[float], correct: Sequence[bool]) -> dict[str, Any]:
    curve = metrics.risk_coverage(conf, correct)
    return {
        "scorer": name,
        "aurc": metrics.aurc(conf, correct),
        "ece": metrics.expected_calibration_error(conf, correct),
        "brier": metrics.brier_score(conf, correct),
        "curve": [
            {"threshold": round(p.threshold, 4), "coverage": p.coverage, "risk": p.risk}
            for p in curve
        ],
    }


async def readings(split: str, args: argparse.Namespace) -> tuple[list[DocumentRun], ...]:
    settings = Settings()
    catalog = ModelCatalog.from_file(API_DIR / settings.model_catalog_path)
    cassette = CassetteModel(args.cassettes / cord.dataset_key(split, args.variant), "replay")
    gateway = ModelGateway(catalog, {"gemini": cassette})
    samples = list(cord.load(split, args.cache, variant=args.variant))
    no_wait = Pacer(0)
    return (
        await evaluate(samples, gateway, ANSWER_MODEL, 8, no_wait),
        await evaluate(samples, gateway, SECOND_MODEL, 8, no_wait),
    )


def build_confidence_result(args: argparse.Namespace) -> dict[str, Any]:
    dev_answers, dev_seconds = asyncio.run(readings("validation", args))
    test_answers, test_seconds = asyncio.run(readings("test", args))
    failed = [r.sample.id for r in (*dev_answers, *test_answers) if r.error]
    if failed:
        raise SystemExit(f"answer readings failed for {len(failed)} documents: {failed[:5]}")

    dev_ocr = args.ocr / cord.dataset_key("validation", args.variant)
    test_ocr = args.ocr / cord.dataset_key("test", args.variant)
    dev = field_records(dev_answers, dev_seconds, dev_ocr)
    test = field_records(test_answers, test_seconds, test_ocr)

    version = f"{PROMPT_VERSION}-{cord.benchmark_name(args.variant)}"
    fit_split = cord.dataset_key("validation", args.variant).removeprefix("cord-")
    model = fit(dev, version, trained_on=f"{cord.DATASET}:{fit_split}")
    CALIBRATION_DIR.mkdir(parents=True, exist_ok=True)
    (CALIBRATION_DIR / f"{version}.json").write_text(model.to_json(), encoding="utf-8")

    dev_conf = [model.probability(r.evidence) for r in dev]
    test_conf = [model.probability(r.evidence) for r in test]
    dev_correct = [r.correct for r in dev]
    test_correct = [r.correct for r in test]
    base_rate = sum(dev_correct) / len(dev_correct)

    return {
        "dataset": cord.DATASET,
        "variant": args.variant,
        "fit_split": "validation",
        "report_split": "test",
        "answer_model": ANSWER_MODEL,
        "second_model": SECOND_MODEL,
        "ocr_engine": json.loads(next(test_ocr.glob("*.json")).read_text("utf-8"))["engine"],
        "confidence_model": {
            "version": model.version,
            "intercept": model.intercept,
            "weights": dict(zip(FEATURES, model.weights, strict=True)),
        },
        "commit": git_commit(),
        "date": datetime.now(UTC).date().isoformat(),
        "fields": {"validation": len(dev), "test": len(test)},
        "errors": {
            "validation": len(dev) - sum(dev_correct),
            "test": len(test) - sum(test_correct),
        },
        "signals_on_test": signal_table(test),
        "scorers": [
            summarise("calibrated signals", test_conf, test_correct),
            summarise(
                "agreement only",
                [float(r.evidence.agrees) for r in test],
                test_correct,
            ),
            summarise("no confidence (accept everything)", [base_rate] * len(test), test_correct),
        ],
        "operating_points": [
            operating_point(t, dev_conf, dev_correct, test, test_conf) for t in TARGETS
        ],
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fit and evaluate field confidence")
    parser.add_argument("--cache", type=Path, default=API_DIR / ".cache/datasets/cord-v2")
    parser.add_argument("--cassettes", type=Path, default=EVALS_DIR / "cassettes")
    parser.add_argument("--ocr", type=Path, default=ocr.OCR_DIR)
    parser.add_argument("--results", type=Path, default=EVALS_DIR / "results")
    parser.add_argument(
        "--variant", choices=sorted(degrade.PROFILES), default=None, help="degraded images"
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    result = build_confidence_result(args)
    name = cord.benchmark_name(args.variant)
    out = args.results / f"confidence-{name}.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    report.write_all(args.results)
    (args.results / f"risk-coverage-{name}.svg").write_text(
        chart.risk_coverage_svg(result), encoding="utf-8"
    )
    for point in result["operating_points"]:
        print(json.dumps(point), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
