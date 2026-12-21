"""The model leaderboard and the cascade analysis, on small synthetic results."""

import json
from pathlib import Path
from typing import Any

import pytest

from evals import cascade, leaderboard
from evals.cascade import Page

CATALOG = """
[models."extract.fast"]
provider = "gemini"
model = "cheap-1"

[models."extract.fast.sample"]
provider = "gemini"
model = "cheap-1"

[models."extract.strong"]
provider = "gemini"
model = "strong-1"

[prices."cheap-1"]
input = 0.30
output = 2.50
source = "https://example.test/prices"
as_of = "2026-12-21"
"""


def result(correct: int, wrong: int, absent: int, *, thinking: float = 0.0) -> dict[str, Any]:
    return {
        "dataset": {"documents": 10},
        "model": {"configured": "cheap-1"},
        "date": "2026-12-21",
        "commit": "abc1234",
        "aggregate": {
            "documents_all_amounts_right": 0.8,
            "invented_values": 1,
            "failed_documents": 0,
            "latency_ms_p50": 2000.0,
            "latency_ms_p95": 5000.0,
            "mean_input_tokens": 1000.0,
            "mean_output_tokens": 200.0,
            "mean_thinking_tokens": thinking,
        },
        "fields": {
            "total": {
                "correct": correct,
                "wrong": wrong,
                "missed": 0,
                "invented": 0,
                "correctly_absent": absent,
            }
        },
    }


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Path, Path]:
    catalog = tmp_path / "models.toml"
    catalog.write_text(CATALOG, encoding="utf-8")
    results = tmp_path / "results"
    (results / "cord-test").mkdir(parents=True)
    (results / "cord-test" / "extract.fast.json").write_text(json.dumps(result(90, 5, 5)))
    (results / "cord-test" / "extract.fast.sample.json").write_text(json.dumps(result(89, 6, 5)))
    return results, catalog


class TestLeaderboard:
    def test_wilson_interval_brackets_the_rate_and_stays_inside_zero_and_one(self) -> None:
        low, high = leaderboard.wilson(95, 100)
        assert low < 0.95 < high
        assert low == pytest.approx(0.8882, abs=1e-4)
        assert high == pytest.approx(0.9785, abs=1e-4)
        assert leaderboard.wilson(100, 100)[1] == 1.0
        assert leaderboard.wilson(0, 10)[0] == 0.0
        with pytest.raises(ValueError, match="positive"):
            leaderboard.wilson(0, 0)

    def test_cost_counts_thinking_tokens_as_output(self) -> None:
        price = leaderboard.Price(input=1.0, output=10.0, source="s", as_of="d")
        aggregate = {
            "mean_input_tokens": 1000,
            "mean_output_tokens": 100,
            "mean_thinking_tokens": 50,
        }
        # 1000 documents x (1000 x $1 + 150 x $10) per million tokens
        assert leaderboard.cost_per_1000(aggregate, price) == pytest.approx(2.5)
        assert leaderboard.cost_per_1000(aggregate, None) is None

    def test_measured_models_get_accuracy_with_its_interval_and_cost(
        self, setup: tuple[Path, Path]
    ) -> None:
        board = leaderboard.build(*setup)
        cord = next(d for d in board["datasets"] if d["key"] == "cord-test")
        fast = next(r for r in cord["rows"] if r["model"] == "extract.fast")
        assert fast["status"] == "measured"
        assert fast["field_accuracy"] == pytest.approx(0.95)
        assert fast["field_accuracy_low"] < 0.95 < fast["field_accuracy_high"]
        assert fast["fields_scored"] == 100
        assert fast["documents_all_right"] == 0.8
        assert fast["cost_per_1000_documents"] == pytest.approx(0.8)
        # The pipeline also pays for the sampled second reading.
        assert fast["pipeline_cost_per_1000_documents"] == pytest.approx(1.6)

    def test_models_not_run_yet_get_the_command_that_would_run_them(
        self, setup: tuple[Path, Path]
    ) -> None:
        board = leaderboard.build(*setup)
        rows = {(d["key"], r["model"]): r for d in board["datasets"] for r in d["rows"]}
        strong = rows[("cord-test", "extract.strong")]
        assert strong["status"] == "not_run"
        assert strong["field_accuracy"] is None
        assert "--model extract.strong" in strong["run_command"]
        assert rows[("freight-test", "extract.fast")]["status"] == "not_run"
        assert "evals.freight.run" in rows[("freight-test", "extract.fast")]["run_command"]

    def test_sampled_readings_are_not_separate_candidates(self, setup: tuple[Path, Path]) -> None:
        board = leaderboard.build(*setup)
        models = {r["model"] for d in board["datasets"] for r in d["rows"]}
        assert models == {"extract.fast", "extract.strong"}

    def test_a_model_without_a_published_price_has_no_cost(self, setup: tuple[Path, Path]) -> None:
        results, catalog = setup
        catalog.write_text(CATALOG.split("[prices")[0], encoding="utf-8")
        board = leaderboard.build(results, catalog)
        fast = board["datasets"][0]["rows"][0]
        assert fast["cost_per_1000_documents"] is None
        assert fast["pipeline_cost_per_1000_documents"] is None

    def test_the_cli_writes_the_file_the_api_serves(
        self, setup: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        results, catalog = setup
        out = tmp_path / "leaderboard.json"
        args = ["--results", str(results), "--catalog", str(catalog), "--output", str(out)]
        assert leaderboard.main(args) == 0
        assert json.loads(out.read_text())["prices"]["cheap-1"]["as_of"] == "2026-12-21"
        printed = capsys.readouterr().err
        assert "extract.fast" in printed
        assert "not run" in printed

    def test_the_committed_leaderboard_matches_the_committed_results(self) -> None:
        built = leaderboard.build(leaderboard.RESULTS_DIR, leaderboard.CATALOG_PATH)
        committed = json.loads(leaderboard.OUTPUT.read_text(encoding="utf-8"))
        assert built == committed, "run: uv run python -m evals.leaderboard"


def pages() -> list[Page]:
    # Confident pages the cheap model gets right; unsure pages it gets wrong and
    # the strong model fixes.
    return [
        Page("a", 4, cheap_right=4, strong_right=4, min_confidence=0.99),
        Page("b", 4, cheap_right=4, strong_right=4, min_confidence=0.95),
        Page("c", 4, cheap_right=2, strong_right=4, min_confidence=0.40),
        Page("d", 4, cheap_right=3, strong_right=3, min_confidence=0.70),
    ]


class TestCascade:
    def test_escalating_unsure_pages_buys_accuracy_for_part_of_the_strong_cost(self) -> None:
        outcome = cascade.cascade(pages(), 0.8, cheap_cost=1.0, strong_cost=10.0)
        assert outcome.escalated == 0.5
        assert outcome.field_accuracy == (4 + 4 + 4 + 3) / 16
        assert outcome.cost_per_1000 == 1.0 + 0.5 * 10.0

    def test_baselines_are_cheap_only_and_strong_only(self) -> None:
        cheap, strong = cascade.baselines(pages(), 1.0, 10.0)
        assert (cheap.field_accuracy, cheap.escalated, cheap.cost_per_1000) == (13 / 16, 0.0, 1.0)
        assert (strong.field_accuracy, strong.escalated, strong.cost_per_1000) == (
            15 / 16,
            1.0,
            10.0,
        )

    def test_a_cut_of_zero_escalates_nothing(self) -> None:
        assert cascade.cascade(pages(), 0.0, 1.0, 10.0).escalated == 0.0

    def test_no_pages_is_an_error(self) -> None:
        with pytest.raises(ValueError, match="no pages"):
            cascade.cascade([], 0.5, 1.0, 1.0)

    def test_results_are_joined_by_page_and_failed_or_unscored_pages_are_left_out(self) -> None:
        def run(outcomes: dict[str, list[str]]) -> dict[str, Any]:
            return {
                "documents": [
                    {"id": page_id, "fields": {f"f{i}": {"outcome": o} for i, o in enumerate(os)}}
                    for page_id, os in outcomes.items()
                ]
            }

        cheap = run({"p1": ["correct", "wrong"], "p2": ["correctly_absent"], "p3": []})
        strong = run({"p1": ["correct", "correct"], "p3": []})
        joined = cascade.join(cheap, strong, {"p1": 0.3, "p2": 0.9, "p3": 0.5})
        assert joined == [Page("p1", 2, cheap_right=1, strong_right=2, min_confidence=0.3)]

    def test_without_strong_results_the_script_says_what_to_record(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert cascade.main(["--results", str(tmp_path)]) == 0
        assert "--model extract.strong --mode record" in capsys.readouterr().err
