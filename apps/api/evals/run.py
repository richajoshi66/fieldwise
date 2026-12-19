"""Run an extraction evaluation and write the results.

From ``apps/api``::

    # re-score from recorded replies (free, no API key, deterministic)
    uv run python -m evals.run --model extract.fast

    # call the model for anything not yet recorded, and record it
    uv run python -m evals.run --model extract.fast --mode record --rpm 10

Outputs, all committed:

    evals/results/cord-test/<model>.json   per-document outcomes and aggregates
    evals/results/summary.json             headline numbers, read by the portfolio site
    evals/RESULTS.md                       the human-readable table
"""

import argparse
import asyncio
import json
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals import cord
from evals.cassette import CassetteModel, Mode
from evals.scoring import (
    OUTCOMES,
    DocumentScore,
    item_f1,
    median,
    percentile,
    score_document,
    summarise_fields,
)
from fieldwise.ai.adapters.gemini import GeminiAdapter
from fieldwise.ai.catalog import ModelCatalog
from fieldwise.ai.gateway import ModelGateway
from fieldwise.ai.port import ImagePart, ModelError, StructuredModel
from fieldwise.core.settings import Settings
from fieldwise.pipeline.extract import PROMPT_VERSION, extract_receipt
from fieldwise.pipeline.receipt import AMOUNT_FIELDS, ReceiptExtraction

EVALS_DIR = Path(__file__).resolve().parent
API_DIR = EVALS_DIR.parent
EMPTY = ReceiptExtraction.model_validate({"items": [], **dict.fromkeys(AMOUNT_FIELDS)})


@dataclass(frozen=True)
class DocumentRun:
    sample: cord.Sample
    score: DocumentScore
    extraction: ReceiptExtraction
    error: str | None
    latency_ms: float | None
    input_tokens: int
    output_tokens: int
    thinking_tokens: int
    provider_model: str | None


class Pacer:
    """Space request starts so that at most ``rpm`` begin in any minute."""

    def __init__(self, rpm: float) -> None:
        self._interval = 60.0 / rpm if rpm > 0 else 0.0
        self._next = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            delay = self._next - now
            self._next = max(now, self._next) + self._interval
        if delay > 0:
            await asyncio.sleep(delay)


async def evaluate(
    samples: Sequence[cord.Sample],
    gateway: ModelGateway,
    model: str,
    concurrency: int,
    pacer: Pacer,
) -> list[DocumentRun]:
    semaphore = asyncio.Semaphore(concurrency)
    done = 0

    async def one(sample: cord.Sample) -> DocumentRun:
        nonlocal done
        async with semaphore:
            await pacer.wait()
            image = ImagePart(sample.image_jpeg, "image/jpeg")
            try:
                result = await extract_receipt(gateway, model, image)
            except ModelError as exc:
                run = DocumentRun(
                    sample,
                    score_document(sample.truth, EMPTY),
                    EMPTY,
                    str(exc),
                    None,
                    0,
                    0,
                    0,
                    None,
                )
            else:
                usage = result.response.usage
                run = DocumentRun(
                    sample,
                    score_document(sample.truth, result.extraction),
                    result.extraction,
                    None,
                    result.response.latency_ms,
                    usage.input_tokens,
                    usage.output_tokens,
                    usage.thinking_tokens,
                    result.response.provider_model,
                )
        done += 1
        mark = "error" if run.error else ("ok" if run.score.all_amounts_right else "diff")
        print(f"[{done:>3}/{len(samples)}] {sample.id} {mark}", file=sys.stderr, flush=True)
        return run

    return list(await asyncio.gather(*(one(s) for s in samples)))


def git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            cwd=API_DIR,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return out.stdout.strip()


def build_result(
    runs: Sequence[DocumentRun], *, model: str, spec_model: str, split: str
) -> dict[str, Any]:
    scores = [r.score for r in runs]
    fields = summarise_fields(scores)
    precision, recall, f1 = item_f1(scores)
    ok = [r for r in runs if r.error is None]
    # One decimal, as stored in recordings, so a replay reproduces a live run exactly.
    latencies = [round(r.latency_ms, 1) for r in ok if r.latency_ms is not None]
    total_fields = sum(s.total for s in fields.values())
    right = sum(s.counts["correct"] + s.counts["correctly_absent"] for s in fields.values())
    versions = sorted({r.provider_model for r in ok if r.provider_model})

    return {
        "dataset": {"name": cord.DATASET, "split": split, "documents": len(runs)},
        "model": {"logical": model, "configured": spec_model, "reported_versions": versions},
        "prompt_version": PROMPT_VERSION,
        "commit": git_commit(),
        "date": datetime.now(UTC).date().isoformat(),
        "aggregate": {
            "documents_all_amounts_right": sum(s.all_amounts_right for s in scores) / len(scores),
            "field_accuracy": right / total_fields if total_fields else 0.0,
            "invented_values": sum(s.counts["invented"] for s in fields.values()),
            "item_price_precision": precision,
            "item_price_recall": recall,
            "item_price_f1": f1,
            "failed_documents": len(runs) - len(ok),
            "latency_ms_p50": median(latencies),
            "latency_ms_p95": percentile(latencies, 95),
            "mean_input_tokens": sum(r.input_tokens for r in ok) / len(ok) if ok else 0,
            "mean_output_tokens": sum(r.output_tokens for r in ok) / len(ok) if ok else 0,
            "mean_thinking_tokens": sum(r.thinking_tokens for r in ok) / len(ok) if ok else 0,
        },
        "fields": {
            name: {
                "printed_on": summary.printed,
                "accuracy": summary.accuracy,
                "accuracy_when_printed": summary.accuracy_when_printed,
                **{outcome: summary.counts[outcome] for outcome in OUTCOMES},
            }
            for name, summary in fields.items()
        },
        "documents": [
            {
                "id": r.sample.id,
                "error": r.error,
                "all_amounts_right": r.score.all_amounts_right,
                "fields": {
                    name: {
                        "outcome": r.score.fields[name],
                        "truth": list(r.sample.truth.amounts.get(name, ())),
                        "predicted": getattr(r.extraction, name),
                    }
                    for name in AMOUNT_FIELDS
                },
                "items": {
                    "matched": r.score.item_matches,
                    "predicted": r.score.items_predicted,
                    "true": r.score.items_true,
                },
            }
            for r in runs
        ],
    }


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def render_report(results_dir: Path) -> str:
    results = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(results_dir.glob("*/*.json"))
    ]
    lines = [
        "# Evaluation results",
        "",
        "Generated by `uv run python -m evals.run`. Do not edit by hand.",
        "",
        "| Dataset | Model | Docs | All amounts right | Field accuracy | Invented values "
        "| Item price F1 | Failed | p50 latency | Date | Commit |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        a = r["aggregate"]
        lines.append(
            f"| {r['dataset']['name']} ({r['dataset']['split']}) "
            f"| `{r['model']['logical']}` ({r['model']['configured']}) "
            f"| {r['dataset']['documents']} | {_pct(a['documents_all_amounts_right'])} "
            f"| {_pct(a['field_accuracy'])} | {a['invented_values']} "
            f"| {_pct(a['item_price_f1'])} | {a['failed_documents']} "
            f"| {a['latency_ms_p50'] / 1000:.1f} s | {r['date']} | `{r['commit']}` |"
        )
    for r in results:
        lines += [
            "",
            f"## {r['model']['logical']} on {r['dataset']['name']} ({r['dataset']['split']})",
            "",
            "| Field | Printed on | Accuracy | Accuracy when printed | Wrong | Missed | Invented |",
            "|---|---|---|---|---|---|---|",
        ]
        for name, f in r["fields"].items():
            lines.append(
                f"| {name} | {f['printed_on']} | {_pct(f['accuracy'])} "
                f"| {_pct(f['accuracy_when_printed'])} | {f['wrong']} | {f['missed']} "
                f"| {f['invented']} |"
            )
    return "\n".join(lines) + "\n"


def write_summary(results_dir: Path, path: Path) -> None:
    metrics = []
    for result_path in sorted(results_dir.glob("*/*.json")):
        r = json.loads(result_path.read_text(encoding="utf-8"))
        a = r["aggregate"]
        common = {
            "model": r["model"]["configured"],
            "dataset": f"{r['dataset']['name']}:{r['dataset']['split']}",
            "date": r["date"],
            "commit": r["commit"],
        }
        metrics += [
            {
                "metric": "documents_all_amounts_right",
                "value": a["documents_all_amounts_right"],
                "unit": "ratio",
                **common,
            },
            {"metric": "field_accuracy", "value": a["field_accuracy"], "unit": "ratio", **common},
            {"metric": "invented_values", "value": a["invented_values"], "unit": "count", **common},
        ]
    path.write_text(json.dumps({"project": "fieldwise", "metrics": metrics}, indent=2) + "\n")


def make_inner(mode: Mode, settings: Settings) -> StructuredModel | None:
    if mode == "replay":
        return None
    if settings.gemini_api_key is None:
        raise SystemExit("FIELDWISE_GEMINI_API_KEY is not set; replay mode needs no key")
    return GeminiAdapter(settings.gemini_api_key.get_secret_value())


async def main_async(args: argparse.Namespace) -> int:
    settings = Settings()
    catalog = ModelCatalog.from_file(API_DIR / settings.model_catalog_path)
    spec = catalog.resolve(args.model)
    dataset_key = f"cord-{args.split}"
    inner = make_inner(args.mode, settings)
    cassette = CassetteModel(args.cassettes / dataset_key, args.mode, inner)
    gateway = ModelGateway(catalog, {spec.provider: cassette})

    samples = list(cord.load(args.split, args.cache, args.limit))
    try:
        pacer = Pacer(0 if args.mode == "replay" else args.rpm)  # replays call nothing
        runs = await evaluate(samples, gateway, args.model, args.concurrency, pacer)
    finally:
        if isinstance(inner, GeminiAdapter):
            await inner.aclose()

    result = build_result(runs, model=args.model, spec_model=spec.model, split=args.split)
    out = args.results / dataset_key / f"{args.model}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_summary(args.results, args.results / "summary.json")
    (args.results.parent / "RESULTS.md").write_text(render_report(args.results), encoding="utf-8")

    a = result["aggregate"]
    print(
        f"{args.model} ({spec.model}) on {len(runs)} receipts: "
        f"all amounts right {_pct(a['documents_all_amounts_right'])}, "
        f"field accuracy {_pct(a['field_accuracy'])}, invented {a['invented_values']}, "
        f"item F1 {_pct(a['item_price_f1'])}, failed {a['failed_documents']}"
    )
    return 1 if a["failed_documents"] and args.mode == "replay" else 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--model", default="extract.fast", help="logical model name")
    parser.add_argument("--split", default="test", choices=["test", "validation"])
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--mode", choices=["replay", "record", "live"], default="replay")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--rpm", type=float, default=10.0, help="maximum request starts a minute")
    parser.add_argument("--cache", type=Path, default=API_DIR / ".cache/datasets/cord-v2")
    parser.add_argument("--cassettes", type=Path, default=EVALS_DIR / "cassettes")
    parser.add_argument("--results", type=Path, default=EVALS_DIR / "results")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    return asyncio.run(main_async(parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
