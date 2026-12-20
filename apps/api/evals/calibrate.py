"""Fit the field-confidence model on a validation split and measure it on test.

From ``apps/api`` (replay only: needs the recorded replies and committed OCR)::

    uv run python -m evals.calibrate [--variant mild]

Steps, for every amount field of every receipt:

1. Replay two readings: ``extract.fast`` (the answer) and ``extract.fast.sample``
   (a sampled second reading, for agreement).
2. Ground the answer in independent OCR and run the arithmetic validators.
3. Fit two logistic regressions from those signals to "the field was right" on
   the validation split: one pooled over all fields, one with an offset per
   field. Grouped cross-validation on validation picks between them; the
   chosen one is saved as the versioned confidence model.
4. Apply it unchanged to the test split. Pick thresholds on validation, report
   coverage, accuracy and straight-through rate on test, overall and per field.

The functions above ``readings`` take field records from any document type;
``evals.freight.calibrate`` uses them for the synthetic freight pack.

Outputs, all committed:

    src/fieldwise/pipeline/calibration/<version>.json   the confidence model
    evals/results/confidence-<benchmark>.json           metrics and curves
    evals/results/risk-coverage-<benchmark>.svg         the chart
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
from fieldwise.pipeline.assess import assess_receipt
from fieldwise.pipeline.confidence import (
    FIELD_PREFIX,
    SIGNALS,
    ConfidenceModel,
    FieldEvidence,
    feature_values,
)
from fieldwise.pipeline.extract import PROMPT_VERSION

ANSWER_MODEL = "extract.fast"
SECOND_MODEL = "extract.fast.sample"
TARGETS = (0.95, 0.98, 0.99, 0.995)
CV_FOLDS = 5
CALIBRATION_DIR = API_DIR / "src/fieldwise/pipeline/calibration"


@dataclass(frozen=True)
class FieldRecord:
    document: str
    evidence: FieldEvidence
    correct: bool

    @property
    def field(self) -> str:
        return self.evidence.field


# --- generic: any document type -------------------------------------------------------


def feature_names(records: Sequence[FieldRecord], per_field: bool) -> list[str]:
    names = list(SIGNALS)
    if per_field:
        names += sorted({f"{FIELD_PREFIX}{r.field}" for r in records})
    return names


def fit(
    records: Sequence[FieldRecord], version: str, trained_on: str, *, per_field: bool = False
) -> ConfidenceModel:
    names = feature_names(records, per_field)
    x = [[feature_values(r.evidence).get(name, 0.0) for name in names] for r in records]
    y = [int(r.correct) for r in records]
    regression = LogisticRegression(alpha=1.0, max_iter=1000).fit(x, y)
    return ConfidenceModel(
        version=version,
        intercept=float(regression.intercept_[0]),
        weights={name: float(w) for name, w in zip(names, regression.coef_[0], strict=True)},
        trained_on=trained_on,
    )


def cross_validated_log_loss(
    records: Sequence[FieldRecord], *, per_field: bool, folds: int = CV_FOLDS
) -> float:
    """Out-of-fold log loss, with whole documents held out together (their fields are related)."""
    documents = sorted({r.document for r in records})
    fold_of = {document: index % folds for index, document in enumerate(documents)}
    confidence: list[float] = []
    correct: list[bool] = []
    for fold in range(folds):
        train = [r for r in records if fold_of[r.document] != fold]
        held = [r for r in records if fold_of[r.document] == fold]
        if not held or len({r.correct for r in train}) < 2:
            continue
        model = fit(train, "cv", "cv", per_field=per_field)
        confidence += [model.probability(r.evidence) for r in held]
        correct += [r.correct for r in held]
    return metrics.log_loss(confidence, correct)


def choose_model(
    dev: Sequence[FieldRecord], version: str, trained_on: str
) -> tuple[ConfidenceModel, ConfidenceModel, dict[str, Any]]:
    """Fit pooled and per-field models; keep the per-field one only if it predicts better.

    Returns the chosen model, the other one, and the comparison. The choice is
    made on validation alone, so the test split stays untouched.
    """
    pooled = fit(dev, version, trained_on)
    per_field = fit(dev, version, trained_on, per_field=True)
    losses = {
        "pooled": cross_validated_log_loss(dev, per_field=False),
        "per_field": cross_validated_log_loss(dev, per_field=True),
    }
    chosen = "per_field" if losses["per_field"] < losses["pooled"] else "pooled"
    selection = {"cv_folds": CV_FOLDS, "cv_log_loss": losses, "chosen": chosen}
    if chosen == "per_field":
        return per_field, pooled, selection
    return pooled, per_field, selection


def signal_table(records: Sequence[FieldRecord]) -> list[dict[str, Any]]:
    """How often fields with each signal value were right: the raw evidence for the model."""
    groups: tuple[tuple[str, Callable[[FieldEvidence], bool]], ...] = (
        ("all fields", lambda _: True),
        ("value extracted", lambda e: e.present),
        ("no value extracted", lambda e: not e.present),
        (
            "no value, OCR found no amount on the page",
            lambda e: not e.present and not e.page_readable,
        ),
        ("no value, OCR read amounts on the page", lambda e: not e.present and e.page_readable),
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


def by_field(
    records: Sequence[FieldRecord], conf: Sequence[float], threshold: float
) -> dict[str, dict[str, int]]:
    """Per field: how many there were, were accepted, were wrong, and were wrong but accepted."""
    table: dict[str, dict[str, int]] = {}
    for record, c in zip(records, conf, strict=True):
        row = table.setdefault(
            record.field, {"fields": 0, "accepted": 0, "errors": 0, "accepted_errors": 0}
        )
        row["fields"] += 1
        row["errors"] += not record.correct
        if c >= threshold:
            row["accepted"] += 1
            row["accepted_errors"] += not record.correct
    return table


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
        "by_field": by_field(test_records, test_conf, threshold),
    }


def summarise(name: str, conf: Sequence[float], correct: Sequence[bool]) -> dict[str, Any]:
    curve = metrics.risk_coverage(conf, correct)
    return {
        "scorer": name,
        "aurc": metrics.aurc(conf, correct),
        "ece": metrics.expected_calibration_error(conf, correct),
        "brier": metrics.brier_score(conf, correct),
        "log_loss": metrics.log_loss(conf, correct),
        "curve": [
            {"threshold": round(p.threshold, 4), "coverage": p.coverage, "risk": p.risk}
            for p in curve
        ],
    }


def model_summary(model: ConfidenceModel) -> dict[str, Any]:
    return {
        "version": model.version,
        "per_field": model.per_field,
        "intercept": model.intercept,
        "weights": dict(model.weights),
    }


def evaluate_confidence(
    dev: Sequence[FieldRecord], test: Sequence[FieldRecord], *, version: str, trained_on: str
) -> tuple[ConfidenceModel, dict[str, Any]]:
    """Choose and fit the model on ``dev``; everything reported is measured on ``test``."""
    model, other, selection = choose_model(dev, version, trained_on)
    dev_conf = [model.probability(r.evidence) for r in dev]
    test_conf = [model.probability(r.evidence) for r in test]
    dev_correct = [r.correct for r in dev]
    test_correct = [r.correct for r in test]
    base_rate = sum(dev_correct) / len(dev_correct)
    other_name = "pooled" if selection["chosen"] == "per_field" else "per-field"

    return model, {
        "confidence_model": model_summary(model),
        "model_selection": {
            **selection,
            "not_chosen_on_test": summarise(
                f"calibrated signals, {other_name}",
                [other.probability(r.evidence) for r in test],
                test_correct,
            )
            | {"curve": None},
        },
        "fields": {"validation": len(dev), "test": len(test)},
        "errors": {
            "validation": len(dev) - sum(dev_correct),
            "test": len(test) - sum(test_correct),
        },
        "validation_curve": [
            {"threshold": round(p.threshold, 4), "coverage": p.coverage, "risk": p.risk}
            for p in metrics.risk_coverage(dev_conf, dev_correct)
        ],
        "signals_on_test": signal_table(test),
        "scorers": [
            summarise("calibrated signals", test_conf, test_correct),
            summarise("agreement only", [float(r.evidence.agrees) for r in test], test_correct),
            summarise("no confidence (accept everything)", [base_rate] * len(test), test_correct),
        ],
        "operating_points": [
            operating_point(t, dev_conf, dev_correct, test, test_conf) for t in TARGETS
        ],
    }


# --- CORD receipts ----------------------------------------------------------------------


def field_records(
    answers: Sequence[DocumentRun], seconds: Sequence[DocumentRun], ocr_dir: Path
) -> list[FieldRecord]:
    records = []
    for answer, second in zip(answers, seconds, strict=True):
        if answer.sample.id != second.sample.id:
            raise ValueError("readings are not aligned by document")
        lines = ocr.load_lines(ocr_dir, answer.sample.id)
        assessment = assess_receipt(answer.extraction, second.extraction, lines)
        for field in assessment.fields:
            outcome = answer.score.fields[field.name]
            records.append(
                FieldRecord(
                    answer.sample.id, field.evidence, outcome in ("correct", "correctly_absent")
                )
            )
    return records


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
    model, measured = evaluate_confidence(
        dev, test, version=version, trained_on=f"{cord.DATASET}:{fit_split}"
    )
    CALIBRATION_DIR.mkdir(parents=True, exist_ok=True)
    (CALIBRATION_DIR / f"{version}.json").write_text(model.to_json(), encoding="utf-8")

    return {
        "benchmark": cord.benchmark_name(args.variant),
        "dataset": cord.DATASET,
        "variant": args.variant,
        "document_type": "receipt",
        "fit_split": "validation",
        "report_split": "test",
        "answer_model": ANSWER_MODEL,
        "second_model": SECOND_MODEL,
        "ocr_engine": json.loads(next(test_ocr.glob("*.json")).read_text("utf-8"))["engine"],
        "commit": git_commit(),
        "date": datetime.now(UTC).date().isoformat(),
        **measured,
    }


def operating_curve(result: dict[str, Any]) -> dict[str, Any]:
    """What the service needs to turn an accuracy target into a threshold, and to say
    what that threshold did on test: both risk-coverage curves of the chosen model."""
    return {
        "version": result["confidence_model"]["version"],
        "validation": result["validation_curve"],
        "test": result["scorers"][0]["curve"],
    }


def write_outputs(result: dict[str, Any], results_dir: Path) -> None:
    name = result["benchmark"]
    version = result["confidence_model"]["version"]
    (CALIBRATION_DIR / f"{version}.curve.json").write_text(
        json.dumps(operating_curve(result), indent=1) + "\n", encoding="utf-8"
    )
    out = results_dir / f"confidence-{name}.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    report.write_all(results_dir)
    (results_dir / f"risk-coverage-{name}.svg").write_text(
        chart.risk_coverage_svg(result), encoding="utf-8"
    )
    print(json.dumps(result["model_selection"]["cv_log_loss"]), file=sys.stderr)
    for point in result["operating_points"]:
        print(json.dumps({k: v for k, v in point.items() if k != "by_field"}), file=sys.stderr)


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
    write_outputs(build_confidence_result(args), args.results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
