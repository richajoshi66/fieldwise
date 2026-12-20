"""Evaluate commercial-invoice extraction on the synthetic freight pack.

From ``apps/api``::

    # re-score from recorded replies (free, no API key, deterministic)
    uv run python -m evals.freight.run --split test --model extract.fast

    # call the model for anything not yet recorded, and record it
    uv run python -m evals.freight.run --split test --model extract.fast --mode record --rpm 10

Each field is compared after normalising by its kind (``pipeline.freight``):
amounts by value, identifiers and codes on letters and digits, dates as dates,
port names case-blind and with or without the country. A value that does not
normalise (an amount field holding "collect") counts as no value.

Outputs, all committed: ``evals/results/freight-<split>/<model>.json``, and the
regenerated ``RESULTS.md`` and ``summary.json``.
"""

import argparse
import asyncio
import json
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals import report
from evals.cassette import CassetteModel
from evals.freight import dataset
from evals.run import API_DIR, EVALS_DIR, Pacer, git_commit, make_inner
from evals.scoring import OUTCOMES, Outcome, median, percentile
from fieldwise.ai.adapters.gemini import GeminiAdapter
from fieldwise.ai.catalog import ModelCatalog
from fieldwise.ai.gateway import ModelGateway
from fieldwise.ai.port import ImagePart, ModelError
from fieldwise.core.settings import Settings
from fieldwise.pipeline.extract import FREIGHT_PROMPT_VERSION, extract_freight_invoice
from fieldwise.pipeline.freight import FREIGHT_FIELDS, FreightInvoiceExtraction, normalize_field
from fieldwise.pipeline.normalize import normalize_amount

EMPTY = FreightInvoiceExtraction.model_validate({"items": [], **dict.fromkeys(FREIGHT_FIELDS)})


def field_outcome(name: str, truth: Sequence[str], predicted: str | None) -> Outcome:
    kind = FREIGHT_FIELDS[name]
    expected = {v for v in (normalize_field(kind, t) for t in truth) if v is not None}
    value = normalize_field(kind, predicted)
    if not expected:
        return "correctly_absent" if value is None else "invented"
    if value is None:
        return "missed"
    return "correct" if value in expected else "wrong"


@dataclass(frozen=True)
class FreightScore:
    fields: Mapping[str, Outcome]
    item_matches: int
    items_predicted: int
    items_true: int

    @property
    def all_fields_right(self) -> bool:
        return all(o in ("correct", "correctly_absent") for o in self.fields.values())


def score_invoice(
    sample: dataset.FreightSample, extraction: FreightInvoiceExtraction
) -> FreightScore:
    fields = {
        name: field_outcome(name, sample.truth[name], getattr(extraction, name))
        for name in FREIGHT_FIELDS
    }
    true = Counter(v for v in map(normalize_amount, sample.item_amounts) if v is not None)
    found = Counter(
        v for v in (normalize_amount(item.amount) for item in extraction.items) if v is not None
    )
    return FreightScore(
        fields, sum((true & found).values()), sum(found.values()), sum(true.values())
    )


@dataclass(frozen=True)
class InvoiceRun:
    sample: dataset.FreightSample
    score: FreightScore
    extraction: FreightInvoiceExtraction
    error: str | None
    latency_ms: float | None
    input_tokens: int
    output_tokens: int
    provider_model: str | None


async def evaluate(
    samples: Sequence[dataset.FreightSample],
    gateway: ModelGateway,
    model: str,
    concurrency: int,
    pacer: Pacer,
) -> list[InvoiceRun]:
    semaphore = asyncio.Semaphore(concurrency)
    done = 0

    async def one(sample: dataset.FreightSample) -> InvoiceRun:
        nonlocal done
        async with semaphore:
            await pacer.wait()
            try:
                result = await extract_freight_invoice(
                    gateway, model, ImagePart(sample.image_jpeg, "image/jpeg")
                )
            except ModelError as exc:
                run = InvoiceRun(
                    sample, score_invoice(sample, EMPTY), EMPTY, str(exc), None, 0, 0, None
                )
            else:
                usage = result.response.usage
                run = InvoiceRun(
                    sample,
                    score_invoice(sample, result.extraction),
                    result.extraction,
                    None,
                    result.response.latency_ms,
                    usage.input_tokens,
                    usage.output_tokens,
                    result.response.provider_model,
                )
        done += 1
        mark = "error" if run.error else ("ok" if run.score.all_fields_right else "diff")
        print(f"[{done:>3}/{len(samples)}] {sample.id} {mark}", file=sys.stderr, flush=True)
        return run

    return list(await asyncio.gather(*(one(s) for s in samples)))


def _accuracy(outcomes: Sequence[Outcome]) -> float:
    right = sum(o in ("correct", "correctly_absent") for o in outcomes)
    return right / len(outcomes) if outcomes else 0.0


def build_result(
    runs: Sequence[InvoiceRun], *, model: str, spec_model: str, split: str
) -> dict[str, Any]:
    ok = [r for r in runs if r.error is None]
    latencies = [round(r.latency_ms, 1) for r in ok if r.latency_ms is not None]
    outcomes = [o for r in runs for o in r.score.fields.values()]
    matches = sum(r.score.item_matches for r in runs)
    predicted = sum(r.score.items_predicted for r in runs)
    true = sum(r.score.items_true for r in runs)
    precision = matches / predicted if predicted else 0.0
    recall = matches / true if true else 0.0

    by_noise: dict[str, dict[str, float | int]] = {}
    for noise in ("light", "medium", "heavy"):
        group = [r for r in runs if r.sample.noise == noise]
        if group:
            by_noise[noise] = {
                "documents": len(group),
                "field_accuracy": _accuracy([o for r in group for o in r.score.fields.values()]),
                "documents_all_fields_right": sum(r.score.all_fields_right for r in group)
                / len(group),
            }

    fields: dict[str, dict[str, Any]] = {}
    for name in FREIGHT_FIELDS:
        counts = Counter(r.score.fields[name] for r in runs)
        printed = counts["correct"] + counts["wrong"] + counts["missed"]
        fields[name] = {
            "kind": FREIGHT_FIELDS[name],
            "printed_on": printed,
            "accuracy": _accuracy([r.score.fields[name] for r in runs]),
            **{outcome: counts[outcome] for outcome in OUTCOMES},
        }

    return {
        "dataset": {
            "name": dataset.DATASET,
            "version": dataset.VERSION,
            "split": split,
            "documents": len(runs),
        },
        "model": {
            "logical": model,
            "configured": spec_model,
            "reported_versions": sorted({r.provider_model for r in ok if r.provider_model}),
        },
        "prompt_version": FREIGHT_PROMPT_VERSION,
        "commit": git_commit(),
        "date": datetime.now(UTC).date().isoformat(),
        "aggregate": {
            "documents_all_fields_right": sum(r.score.all_fields_right for r in runs) / len(runs),
            "field_accuracy": _accuracy(outcomes),
            "invented_values": sum(o == "invented" for o in outcomes),
            "item_amount_f1": 2 * precision * recall / (precision + recall)
            if precision + recall
            else 0.0,
            "failed_documents": len(runs) - len(ok),
            "latency_ms_p50": median(latencies),
            "latency_ms_p95": percentile(latencies, 95),
            "mean_input_tokens": sum(r.input_tokens for r in ok) / len(ok) if ok else 0,
            "mean_output_tokens": sum(r.output_tokens for r in ok) / len(ok) if ok else 0,
        },
        "by_noise": by_noise,
        "fields": fields,
        "documents": [
            {
                "id": r.sample.id,
                "layout": r.sample.layout,
                "noise": r.sample.noise,
                "error": r.error,
                "fields": {
                    name: {
                        "outcome": r.score.fields[name],
                        "truth": list(r.sample.truth[name]),
                        "predicted": getattr(r.extraction, name),
                    }
                    for name in FREIGHT_FIELDS
                },
            }
            for r in runs
        ],
    }


def gateway_for(args: argparse.Namespace, inner: Any) -> tuple[ModelGateway, str]:
    settings = Settings()
    catalog = ModelCatalog.from_file(API_DIR / settings.model_catalog_path)
    spec = catalog.resolve(args.model)
    cassette = CassetteModel(args.cassettes / dataset.dataset_key(args.split), args.mode, inner)
    return ModelGateway(catalog, {spec.provider: cassette}), spec.model


async def main_async(args: argparse.Namespace) -> int:
    inner = make_inner(args.mode, Settings())
    gateway, spec_model = gateway_for(args, inner)
    samples = list(dataset.load(args.split, args.limit))
    try:
        pacer = Pacer(0 if args.mode == "replay" else args.rpm)
        runs = await evaluate(samples, gateway, args.model, args.concurrency, pacer)
    finally:
        if isinstance(inner, GeminiAdapter):
            await inner.aclose()

    result = build_result(runs, model=args.model, spec_model=spec_model, split=args.split)
    out = args.results / dataset.dataset_key(args.split) / f"{args.model}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report.write_all(args.results)

    a = result["aggregate"]
    print(
        f"{args.model} ({spec_model}) on {len(runs)} invoices: "
        f"all fields right {report.pct(a['documents_all_fields_right'])}, "
        f"field accuracy {report.pct(a['field_accuracy'])}, invented {a['invented_values']}, "
        f"item F1 {report.pct(a['item_amount_f1'])}, failed {a['failed_documents']}"
    )
    return 1 if a["failed_documents"] and args.mode == "replay" else 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate extraction on the freight pack")
    parser.add_argument("--model", default="extract.fast", help="logical model name")
    parser.add_argument("--split", default="test", choices=sorted(dataset.SPLITS))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--mode", choices=["replay", "record", "live"], default="replay")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--rpm", type=float, default=10.0, help="maximum request starts a minute")
    parser.add_argument("--cassettes", type=Path, default=EVALS_DIR / "cassettes")
    parser.add_argument("--results", type=Path, default=EVALS_DIR / "results")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    return asyncio.run(main_async(parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
