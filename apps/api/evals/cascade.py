"""Would a cascade pay off? Read every page with the cheap model; send only the
pages it is unsure of to the strong one.

From ``apps/api``, once the strong model has been recorded on the degraded
receipt test split::

    uv run python -m evals.run --split test --variant mild --model extract.strong --mode record
    uv run python -m evals.cascade

A page escalates when its least confident field is below the cut. For each cut
the script reports field accuracy, the share of pages escalated and the cost
per 1,000 pages, next to the two baselines: cheap model only, strong model only.
The confidence is the same calibrated score the product uses, fitted on the
validation split, so the cut is chosen without looking at test answers.

Until the strong model's results exist, the script says so and exits: the
analysis is written and tested (``tests/evals/test_cascade.py``) on synthetic
pages, and needs only the recording to run on real ones.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from evals.leaderboard import CATALOG_PATH, RESULTS_DIR, cost_per_1000, load_catalog

DATASET = "cord-test-mild"
RIGHT = ("correct", "correctly_absent")
DEFAULT_CUTS = (0.5, 0.7, 0.8, 0.9, 0.95, 0.98)


@dataclass(frozen=True)
class Page:
    id: str
    fields: int
    cheap_right: int
    strong_right: int
    min_confidence: float


@dataclass(frozen=True)
class Outcome:
    cut: float | None  # None for a baseline
    label: str
    field_accuracy: float
    escalated: float
    cost_per_1000: float


def cascade(pages: Sequence[Page], cut: float, cheap_cost: float, strong_cost: float) -> Outcome:
    """Every page pays for the cheap readings; escalated pages also pay for the strong one."""
    if not pages:
        raise ValueError("no pages")
    escalated = [p for p in pages if p.min_confidence < cut]
    right = sum(p.strong_right if p.min_confidence < cut else p.cheap_right for p in pages)
    total = sum(p.fields for p in pages)
    share = len(escalated) / len(pages)
    return Outcome(
        cut, f"cascade below {cut:.2f}", right / total, share, cheap_cost + share * strong_cost
    )


def baselines(pages: Sequence[Page], cheap_cost: float, strong_cost: float) -> list[Outcome]:
    total = sum(p.fields for p in pages)
    return [
        Outcome(None, "cheap only", sum(p.cheap_right for p in pages) / total, 0.0, cheap_cost),
        Outcome(None, "strong only", sum(p.strong_right for p in pages) / total, 1.0, strong_cost),
    ]


def right_by_page(result: Mapping[str, Any]) -> dict[str, tuple[int, int]]:
    """Per page: (fields right, fields scored). A page that failed scores zero right."""
    pages = {}
    for document in result["documents"]:
        fields = document.get("fields") or {}
        right = sum(1 for f in fields.values() if f["outcome"] in RIGHT)
        pages[document["id"]] = (right, len(fields))
    return pages


def join(
    cheap: Mapping[str, Any], strong: Mapping[str, Any], confidence: Mapping[str, float]
) -> list[Page]:
    cheap_pages, strong_pages = right_by_page(cheap), right_by_page(strong)
    pages = []
    for page_id, (cheap_right, fields) in cheap_pages.items():
        if page_id not in strong_pages or page_id not in confidence or fields == 0:
            continue
        strong_right, _ = strong_pages[page_id]
        pages.append(Page(page_id, fields, cheap_right, strong_right, confidence[page_id]))
    return pages


async def _confidences() -> dict[str, float]:  # pragma: no cover - needs the dataset cache
    from evals.seed_demo import receipts  # the same scoring the product uses

    documents = await receipts(None)
    return {Path(d.image_key).stem: min(d.confidences.values()) for d in documents if d.confidences}


def _run(directory: Path, strong_path: Path, catalog: Path) -> None:  # pragma: no cover
    models, prices = load_catalog(catalog)
    cheap = json.loads((directory / "extract.fast.json").read_text("utf-8"))
    sample = json.loads((directory / "extract.fast.sample.json").read_text("utf-8"))
    strong = json.loads(strong_path.read_text("utf-8"))
    cheap_price = prices.get(models["extract.fast"])
    strong_price = prices.get(models["extract.strong"])
    # The product always takes two cheap readings (the answer and the sample).
    cheap_cost = (cost_per_1000(cheap["aggregate"], cheap_price) or 0.0) + (
        cost_per_1000(sample["aggregate"], cheap_price) or 0.0
    )
    strong_cost = cost_per_1000(strong["aggregate"], strong_price) or 0.0
    pages = join(cheap, strong, asyncio.run(_confidences()))
    outcomes = baselines(pages, cheap_cost, strong_cost) + [
        cascade(pages, cut, cheap_cost, strong_cost) for cut in DEFAULT_CUTS
    ]
    print(f"{len(pages)} pages", file=sys.stderr)
    for o in outcomes:
        print(
            f"{o.label:<22} field accuracy {o.field_accuracy:.1%}  escalated {o.escalated:.0%}  "
            f"${o.cost_per_1000:.2f} per 1,000 pages",
            file=sys.stderr,
        )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate a cheap-then-strong cascade")
    parser.add_argument("--results", type=Path, default=RESULTS_DIR)
    parser.add_argument("--catalog", type=Path, default=CATALOG_PATH)
    args = parser.parse_args(argv)
    directory = args.results / DATASET
    strong_path = directory / "extract.strong.json"
    if not strong_path.is_file():
        print(
            f"needs extract.strong results for {DATASET}; record them with:\n"
            "  uv run python -m evals.run --split test --variant mild "
            "--model extract.strong --mode record",
            file=sys.stderr,
        )
        return 0
    _run(directory, strong_path, args.catalog)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
