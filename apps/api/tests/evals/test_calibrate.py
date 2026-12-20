import json
from pathlib import Path
from typing import Any

import pytest

from evals import chart, cord, report
from evals.calibrate import (
    FieldRecord,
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
        present=True, agrees=True, grounded=True, validator="pass"
    )
    assert total.correct
    change = records["change_price"]
    assert change.evidence == FieldEvidence(
        present=True, agrees=False, grounded=False, validator="fail"
    )
    assert not change.correct
    assert records["tax_price"].evidence.present is False
    assert records["tax_price"].correct


def test_misaligned_readings_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="aligned"):
        field_records([run("a", extraction())], [run("b", extraction())], tmp_path)


def record(document: str, correct: bool, agrees: bool) -> FieldRecord:
    evidence = FieldEvidence(present=True, agrees=agrees, grounded=agrees, validator="none")
    return FieldRecord(document, "total_price", evidence, correct)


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
    degraded = {**confidence, "variant": "mild"}
    (tmp_path / "results" / "confidence-cord-mild.json").write_text(
        json.dumps(degraded), encoding="utf-8"
    )

    report.write_all(tmp_path / "results")

    text = (tmp_path / "RESULTS.md").read_text(encoding="utf-8")
    assert "## Field confidence: cord, clean images" in text
    assert "## Field confidence: cord, mild degradation" in text
    assert "not reachable on validation" in text
    assert "| calibrated signals | 0.2500 |" in text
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
