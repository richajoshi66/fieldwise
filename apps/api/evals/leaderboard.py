"""Compare models on the test splits: accuracy, with its uncertainty, against cost.

From ``apps/api``::

    uv run python -m evals.leaderboard

Reads every result in ``evals/results/<dataset>/<model>.json`` and writes
``src/fieldwise/features/catalog/leaderboard.json``, which the API serves at
``GET /v1/leaderboard``. Nothing is called and nothing is billed: it only
summarises runs that were recorded.

Every model in ``config/models.toml`` gets a row for every test dataset. A model
that has not been run there gets a ``not_run`` row with the command that would
run it, so the comparison is ready the day quota allows it. Sampled readings
(``*.sample``) are not separate candidates: they are the second reading the
pipeline takes, and count towards the pipeline's cost.

Field accuracy comes with a 95% Wilson score interval. With a few hundred fields
per dataset, two models a point apart are often not distinguishable, and the
interval says so where a bare percentage would not.
"""

import argparse
import json
import math
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from evals.run import API_DIR, EVALS_DIR

RESULTS_DIR = EVALS_DIR / "results"
CATALOG_PATH = API_DIR / "config" / "models.toml"
OUTPUT = API_DIR / "src" / "fieldwise" / "features" / "catalog" / "leaderboard.json"


@dataclass(frozen=True)
class Dataset:
    key: str
    label: str
    document_type: str
    run_command: str


DATASETS: Sequence[Dataset] = (
    Dataset(
        "cord-test",
        "Receipts: CORD v2 test, as scanned",
        "receipt",
        "uv run python -m evals.run --split test --model {model} --mode record",
    ),
    Dataset(
        "cord-test-mild",
        "Receipts: CORD v2 test, degraded like a phone photo",
        "receipt",
        "uv run python -m evals.run --split test --variant mild --model {model} --mode record",
    ),
    Dataset(
        "freight-test",
        "Commercial invoices: synthetic freight test",
        "commercial_invoice",
        "uv run python -m evals.freight.run --split test --model {model} --mode record",
    ),
)


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    source: str
    as_of: str
    note: str | None = None


@dataclass(frozen=True)
class Row:
    model: str
    provider_model: str
    status: str  # "measured" or "not_run"
    documents: int | None = None
    field_accuracy: float | None = None
    field_accuracy_low: float | None = None
    field_accuracy_high: float | None = None
    fields_scored: int | None = None
    documents_all_right: float | None = None
    invented_values: int | None = None
    failed_documents: int | None = None
    latency_ms_p50: float | None = None
    latency_ms_p95: float | None = None
    mean_input_tokens: float | None = None
    mean_output_tokens: float | None = None
    mean_thinking_tokens: float | None = None
    cost_per_1000_documents: float | None = None
    pipeline_cost_per_1000_documents: float | None = None
    date: str | None = None
    commit: str | None = None
    run_command: str | None = None


def wilson(correct: int, total: int, z: float = 1.959964) -> tuple[float, float]:
    """The 95% Wilson score interval for a proportion. Better than the normal
    approximation near 0 and 1, which is exactly where field accuracy sits."""
    if total <= 0:
        raise ValueError("total must be positive")
    p = correct / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)


def field_counts(fields: Mapping[str, Mapping[str, Any]]) -> tuple[int, int]:
    """(right, scored) over every field of every document: right means the value
    matched, or the field was correctly left empty."""
    right = sum(int(f["correct"]) + int(f["correctly_absent"]) for f in fields.values())
    scored = sum(
        int(f[k])
        for f in fields.values()
        for k in ("correct", "wrong", "missed", "invented", "correctly_absent")
    )
    return right, scored


def cost_per_1000(aggregate: Mapping[str, Any], price: Price | None) -> float | None:
    if price is None:
        return None
    tokens_in = float(aggregate.get("mean_input_tokens", 0.0))
    tokens_out = float(aggregate.get("mean_output_tokens", 0.0)) + float(
        aggregate.get("mean_thinking_tokens", 0.0)
    )
    return 1000 * (tokens_in * price.input + tokens_out * price.output) / 1_000_000


def load_catalog(path: Path) -> tuple[dict[str, str], dict[str, Price]]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    models = {name: str(entry["model"]) for name, entry in data.get("models", {}).items()}
    prices = {
        name: Price(
            input=float(entry["input"]),
            output=float(entry["output"]),
            source=str(entry["source"]),
            as_of=str(entry["as_of"]),
            note=entry.get("note"),
        )
        for name, entry in data.get("prices", {}).items()
    }
    return models, prices


def measured_row(
    model: str, result: Mapping[str, Any], price: Price | None, sample: Mapping[str, Any] | None
) -> Row:
    aggregate = result["aggregate"]
    right, scored = field_counts(result["fields"])
    low, high = wilson(right, scored)
    cost = cost_per_1000(aggregate, price)
    sample_cost = cost_per_1000(sample["aggregate"], price) if sample is not None else None
    all_right = aggregate.get(
        "documents_all_amounts_right", aggregate.get("documents_all_fields_right")
    )
    return Row(
        model=model,
        provider_model=str(result["model"]["configured"]),
        status="measured",
        documents=int(result["dataset"]["documents"]),
        field_accuracy=right / scored,
        field_accuracy_low=low,
        field_accuracy_high=high,
        fields_scored=scored,
        documents_all_right=float(all_right) if all_right is not None else None,
        invented_values=int(aggregate["invented_values"]),
        failed_documents=int(aggregate["failed_documents"]),
        latency_ms_p50=float(aggregate["latency_ms_p50"]),
        latency_ms_p95=float(aggregate["latency_ms_p95"]),
        mean_input_tokens=float(aggregate["mean_input_tokens"]),
        mean_output_tokens=float(aggregate["mean_output_tokens"]),
        mean_thinking_tokens=float(aggregate.get("mean_thinking_tokens", 0.0)),
        cost_per_1000_documents=cost,
        pipeline_cost_per_1000_documents=(
            cost + sample_cost if cost is not None and sample_cost is not None else None
        ),
        date=str(result.get("date")),
        commit=str(result.get("commit")),
    )


def _read(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def build(results_dir: Path, catalog_path: Path) -> dict[str, Any]:
    models, prices = load_catalog(catalog_path)
    candidates = [name for name in models if not name.endswith(".sample")]
    datasets = []
    for dataset in DATASETS:
        rows = []
        for model in candidates:
            result = _read(results_dir / dataset.key / f"{model}.json")
            price = prices.get(models[model])
            if result is None:
                rows.append(
                    Row(
                        model=model,
                        provider_model=models[model],
                        status="not_run",
                        run_command=dataset.run_command.format(model=model),
                    )
                )
                continue
            sample = _read(results_dir / dataset.key / f"{model}.sample.json")
            rows.append(measured_row(model, result, price, sample))
        datasets.append(
            {
                "key": dataset.key,
                "label": dataset.label,
                "document_type": dataset.document_type,
                "rows": [asdict(r) for r in rows],
            }
        )
    return {
        "note": (
            "Cost is estimated from mean tokens per document and published prices; "
            "pipeline cost adds the second, sampled reading Fieldwise takes for "
            "self-consistency. Rows marked not_run have not been recorded."
        ),
        "prices": {name: asdict(price) for name, price in prices.items()},
        "datasets": datasets,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the model leaderboard")
    parser.add_argument("--results", type=Path, default=RESULTS_DIR)
    parser.add_argument("--catalog", type=Path, default=CATALOG_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    board = build(args.results, args.catalog)
    args.output.write_text(json.dumps(board, indent=1) + "\n", encoding="utf-8")
    for dataset in board["datasets"]:
        for row in dataset["rows"]:
            if row["status"] == "measured":
                print(
                    f"{dataset['key']:<16} {row['model']:<16} field accuracy "
                    f"{row['field_accuracy']:.1%} "
                    f"[{row['field_accuracy_low']:.1%}, {row['field_accuracy_high']:.1%}]",
                    file=sys.stderr,
                )
            else:
                print(f"{dataset['key']:<16} {row['model']:<16} not run", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
