import json
from pathlib import Path
from typing import Any

import pytest

from evals import chart, cord, report
from evals.calibrate import (
    FieldRecord,
    choose_model,
    cross_validated_log_loss,
    evaluate_confidence,
    field_records,
    fit,
    operating_point,
    signal_table,
    summarise,
)
from evals.ocr import lines_to_json
from evals.run import DocumentRun
from evals.scoring import score_document
from fieldwise.pipeline.confidence import FieldEvidence
from fieldwise.pipeline.page import Box, OcrLine
from fieldwise.pipeline.receipt import AMOUNT_FIELDS, ReceiptExtraction

TRUTH = cord.parse_truth(
    {
        "menu": [{"nm": "Tea", "cnt": "1", "price": "20.000"}],
        "total": {"total_price": "20.000", "cashprice": "50.000", "changeprice": "30.000"},
    }
)


def extraction(**amounts: str) -> ReceiptExtraction:
    data: dict[str, Any] = dict.fromkeys(AMOUNT_FIELDS)
    data.update(amounts)
    data["items"] = [{"name": "Tea", "quantity": "1", "price": "20.000"}]
    return ReceiptExtraction.model_validate(data)


def run(sample_id: str, found: ReceiptExtraction) -> DocumentRun:
    sample = cord.Sample(sample_id, b"", TRUTH)
    return DocumentRun(sample, score_document(TRUTH, found), found, None, 1.0, 1, 1, 0, "m")


def test_field_records_combine_agreement_grounding_and_validators(tmp_path: Path) -> None:
    lines = [OcrLine(text, 0.99, Box(0, 0, 1, 1)) for text in ("TOTAL 20.000", "CASH 50.000")]
    (tmp_path / "r1.json").write_text(lines_to_json(lines, "test"), encoding="utf-8")
    answer = run("r1", extraction(total_price="20.000", cash_price="50.000", change_price="3.000"))
    second = run("r1", extraction(total_price="20,000", cash_price="50.000", change_price="30.000"))

    records = {r.field: r for r in field_records([answer], [second], tmp_path)}

    assert len(records) == len(AMOUNT_FIELDS)
    total = records["total_price"]
    assert total.evidence == FieldEvidence(
        "total_price", present=True, agrees=True, grounded=True, validator="pass"
    )
    assert total.correct
    change = records["change_price"]
    assert change.evidence == FieldEvidence(
        "change_price", present=True, agrees=False, grounded=False, validator="fail"
    )
    assert not change.correct
    assert records["tax_price"].evidence.present is False
    assert records["tax_price"].correct


def test_misaligned_readings_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="aligned"):
        field_records([run("a", extraction())], [run("b", extraction())], tmp_path)


def record(document: str, correct: bool, agrees: bool, field: str = "total_price") -> FieldRecord:
    evidence = FieldEvidence(field, present=True, agrees=agrees, grounded=agrees, validator="none")
    return FieldRecord(document, evidence, correct)


def test_a_fitted_model_trusts_signals_that_predicted_correctness() -> None:
    records = [record(f"d{i}", True, True) for i in range(40)]
    records += [record(f"e{i}", i < 2, False) for i in range(10)]

    model = fit(records, "v", "synthetic")

    agreeing = model.probability(records[0].evidence)
    disagreeing = model.probability(records[-1].evidence)
    assert agreeing > 0.9 > disagreeing


def test_operating_point_reports_coverage_and_straight_through_on_test() -> None:
    dev_conf = [0.95, 0.9, 0.2]
    dev_correct = [True, True, False]
    test_records = [record("a", True, True), record("a", True, True), record("b", False, False)]
    test_conf = [0.95, 0.92, 0.1]

    point = operating_point(0.99, dev_conf, dev_correct, test_records, test_conf)

    assert point["threshold"] == 0.9
    assert point["coverage"] == pytest.approx(2 / 3)
    assert point["accepted_accuracy"] == 1.0
    assert point["accepted_errors"] == 0
    assert point["straight_through_documents"] == 1
    assert point["straight_through_rate"] == 0.5
    assert point["straight_through_all_right"] == 1
    assert operating_point(0.99, [0.9], [False], test_records, test_conf)["threshold"] is None


def test_signal_table_and_report_section(tmp_path: Path) -> None:
    records = [record("a", True, True), record("b", False, False)]
    rows = {row["signal"]: row for row in signal_table(records)}
    assert rows["readings disagree"] == {
        "signal": "readings disagree",
        "fields": 1,
        "errors": 1,
        "accuracy": 0.0,
    }
    assert rows["validators failed"]["accuracy"] is None

    scorer = summarise("calibrated signals", [0.9, 0.1], [True, False])
    confidence = {
        "dataset": "cord",
        "report_split": "test",
        "fields": {"validation": 8, "test": 2},
        "errors": {"validation": 1, "test": 1},
        "answer_model": "extract.fast",
        "second_model": "extract.fast.sample",
        "ocr_engine": "rapidocr",
        "commit": "abc",
        "date": "2026-12-20",
        "signals_on_test": list(rows.values()),
        "scorers": [scorer],
        "operating_points": [
            {"target_accuracy": 0.999, "threshold": None},
            operating_point(0.99, [0.9, 0.1], [True, False], records, [0.9, 0.1]),
        ],
    }
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "confidence-cord.json").write_text(
        json.dumps(confidence), encoding="utf-8"
    )
    degraded = {
        **confidence,
        "variant": "mild",
        "model_selection": {
            "cv_folds": 5,
            "cv_log_loss": {"pooled": 0.2, "per_field": 0.1},
            "chosen": "per_field",
            "not_chosen_on_test": scorer | {"curve": None},
        },
    }
    (tmp_path / "results" / "confidence-cord-mild.json").write_text(
        json.dumps(degraded), encoding="utf-8"
    )

    report.write_all(tmp_path / "results")

    text = (tmp_path / "RESULTS.md").read_text(encoding="utf-8")
    assert "## Field confidence: cord, clean images" in text
    assert "## Field confidence: cord, mild degradation" in text
    assert "not reachable on validation" in text
    assert "| calibrated signals | 0.2500 |" in text
    assert "Kept: **one offset per field**" in text
    assert "### Per field at the 99.0% threshold, on test" in text
    assert "| total_price | 2 | 1 | 1 | 0 | 1 |" in text
    metrics = (tmp_path / "results" / "summary.json").read_text(encoding="utf-8")
    assert "straight_through_rate_at_99pct" in metrics
    assert '"dataset": "cord:test-mild"' in metrics

    svg = chart.risk_coverage_svg(confidence)
    assert svg.startswith("<svg")
    assert svg.rstrip().endswith("</svg>")
    assert "calibrated signals" in svg
    assert "threshold for 99%" in svg
    assert "threshold for 99.9%" not in svg  # unreachable targets are not drawn
    assert "(mild degradation)" in chart.risk_coverage_svg(degraded)
    synthetic = {**confidence, "images": "scan noise", "field_kind": "fields"}
    assert "(scan noise)" in chart.risk_coverage_svg(synthetic)
    assert "## Field confidence: cord, scan noise" in "\n".join(report.render_confidence(synthetic))


def test_an_empty_ocr_page_marks_every_field_unreadable(tmp_path: Path) -> None:
    lines = [OcrLine("RECEIPT", 0.5, Box(0, 0, 1, 1))]
    (tmp_path / "r1.json").write_text(lines_to_json(lines, "test"), encoding="utf-8")
    answer = run("r1", extraction())

    records = field_records([answer], [answer], tmp_path)

    assert all(not r.evidence.page_readable for r in records)
    assert {r.field for r in records} == set(AMOUNT_FIELDS)


def mixed_records() -> list[FieldRecord]:
    """Two fields that behave differently: tax is wrong far more often when readings agree."""
    records = []
    for i in range(60):
        records.append(record(f"d{i}", True, True, "total_price"))
        records.append(record(f"d{i}", i % 3 != 0, True, "tax_price"))
        records.append(record(f"d{i}", i % 10 == 0, False, "cash_price"))
    return records


def test_per_field_offsets_are_kept_only_when_cross_validation_prefers_them() -> None:
    records = mixed_records()

    model, other, selection = choose_model(records, "v", "synthetic")

    assert selection["chosen"] == "per_field"
    assert selection["cv_log_loss"]["per_field"] < selection["cv_log_loss"]["pooled"]
    assert model.per_field
    assert not other.per_field
    pooled_only = [r for r in records if r.field == "total_price"] + [
        record(f"e{i}", i < 2, False) for i in range(20)
    ]
    assert choose_model(pooled_only, "v", "synthetic")[2]["chosen"] == "pooled"


def test_cross_validation_skips_folds_with_one_outcome() -> None:
    records = [record(f"d{i}", True, True) for i in range(4)] + [record("d0", False, False)]

    loss = cross_validated_log_loss(records, per_field=False, folds=5)

    assert loss > 0


def test_evaluate_confidence_reports_on_test_with_the_model_chosen_on_validation() -> None:
    dev = mixed_records()
    test = mixed_records()

    model, measured = evaluate_confidence(dev, test, version="v", trained_on="synthetic")

    assert measured["confidence_model"]["per_field"] is model.per_field
    assert measured["fields"] == {"validation": 180, "test": 180}
    assert measured["scorers"][0]["scorer"] == "calibrated signals"
    assert measured["model_selection"]["not_chosen_on_test"]["curve"] is None
    reached = [p for p in measured["operating_points"] if p["threshold"] is not None]
    assert reached
    assert set(reached[0]["by_field"]) == {"total_price", "tax_price", "cash_price"}
