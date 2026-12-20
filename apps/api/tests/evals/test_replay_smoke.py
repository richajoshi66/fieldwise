"""End-to-end evaluation on three committed receipts, replayed from recordings.

This is the evaluation smoke test that CI runs: no API key, no network, and the
same answer every time.
"""

import json
from pathlib import Path

import pytest

from evals import cord, report
from evals.cassette import CassetteModel
from evals.run import Pacer, build_result, evaluate
from fieldwise.ai.catalog import ModelCatalog
from fieldwise.ai.gateway import ModelGateway

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "cord"
CATALOG = Path(__file__).resolve().parents[2] / "config" / "models.toml"


def fixture_samples() -> list[cord.Sample]:
    truths = json.loads((FIXTURES / "ground_truth.json").read_text(encoding="utf-8"))
    return [
        cord.Sample(sample_id, (FIXTURES / f"{sample_id}.jpg").read_bytes(), cord.parse_truth(gt))
        for sample_id, gt in truths.items()
    ]


@pytest.fixture
def gateway() -> ModelGateway:
    catalog = ModelCatalog.from_file(CATALOG)
    return ModelGateway(catalog, {"gemini": CassetteModel(FIXTURES / "cassettes", "replay")})


async def test_replayed_evaluation_scores_every_receipt(
    gateway: ModelGateway, tmp_path: Path
) -> None:
    runs = await evaluate(fixture_samples(), gateway, "extract.fast", 2, Pacer(0))

    result = build_result(runs, model="extract.fast", spec_model="m", split="test")

    assert [r.error for r in runs] == [None, None, None]
    assert result["dataset"]["documents"] == 3
    assert result["aggregate"]["failed_documents"] == 0
    assert result["aggregate"]["mean_input_tokens"] > 0
    assert len(result["documents"]) == 3
    assert 0 <= result["aggregate"]["field_accuracy"] <= 1

    results_dir = tmp_path / "results"
    (results_dir / "cord-test").mkdir(parents=True)
    (results_dir / "cord-test" / "extract.fast.json").write_text(json.dumps(result))
    report.write_all(results_dir)

    summary = json.loads((results_dir / "summary.json").read_text())
    assert {m["metric"] for m in summary["metrics"]} == {
        "documents_all_amounts_right",
        "field_accuracy",
        "invented_values",
    }
    assert "| total_price | 3 |" in (tmp_path / "RESULTS.md").read_text()
    assert "## Field confidence" not in (tmp_path / "RESULTS.md").read_text()


async def test_a_receipt_without_a_recording_counts_as_failed(gateway: ModelGateway) -> None:
    sample = fixture_samples()[0]
    unrecorded = cord.Sample("unrecorded", sample.image_jpeg + b"\x00", sample.truth)

    runs = await evaluate([unrecorded], gateway, "extract.fast", 1, Pacer(0))

    assert runs[0].error is not None
    assert "no recording" in runs[0].error
    assert not runs[0].score.all_amounts_right
