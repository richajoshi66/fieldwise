"""Write ``RESULTS.md`` and ``summary.json`` from the committed result files.

Both are regenerated in full by ``evals.run`` and ``evals.calibrate``, so they
always agree with the JSON beside them and are never edited by hand.
"""

import json
from pathlib import Path
from typing import Any


def pct(value: float | None, digits: int = 1) -> str:
    return "n/a" if value is None else f"{value * 100:.{digits}f}%"


def _split(dataset: dict[str, Any]) -> str:
    variant = dataset.get("variant")
    return dataset["split"] if not variant else f"{dataset['split']}, {variant} degradation"


def _key(split: str, variant: str | None) -> str:
    return split if not variant else f"{split}-{variant}"


def _extraction_results(results_dir: Path) -> list[dict[str, Any]]:
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(results_dir.glob("cord-*/*.json"))
    ]


def _confidence_results(results_dir: Path) -> list[dict[str, Any]]:
    """One per benchmark: ``confidence-cord.json``, ``confidence-cord-mild.json``."""
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(results_dir.glob("confidence-*.json"))
    ]


def _images(c: dict[str, Any]) -> str:
    variant = c.get("variant")
    return "clean images" if not variant else f"{variant} degradation"


def render_extraction(results: list[dict[str, Any]]) -> list[str]:
    lines = [
        "## Extraction",
        "",
        "| Dataset | Model | Docs | All amounts right | Field accuracy | Invented values "
        "| Item price F1 | Failed | p50 latency | Date | Commit |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        a = r["aggregate"]
        lines.append(
            f"| {r['dataset']['name']} ({_split(r['dataset'])}) "
            f"| `{r['model']['logical']}` ({r['model']['configured']}) "
            f"| {r['dataset']['documents']} | {pct(a['documents_all_amounts_right'])} "
            f"| {pct(a['field_accuracy'])} | {a['invented_values']} "
            f"| {pct(a['item_price_f1'])} | {a['failed_documents']} "
            f"| {a['latency_ms_p50'] / 1000:.1f} s | {r['date']} | `{r['commit']}` |"
        )
    for r in results:
        lines += [
            "",
            f"### {r['model']['logical']} on {r['dataset']['name']} ({_split(r['dataset'])})",
            "",
            "| Field | Printed on | Accuracy | Accuracy when printed | Wrong | Missed | Invented |",
            "|---|---|---|---|---|---|---|",
        ]
        for name, f in r["fields"].items():
            lines.append(
                f"| {name} | {f['printed_on']} | {pct(f['accuracy'])} "
                f"| {pct(f['accuracy_when_printed'])} | {f['wrong']} | {f['missed']} "
                f"| {f['invented']} |"
            )
    return lines


def render_confidence(c: dict[str, Any]) -> list[str]:
    lines = [
        f"## Field confidence: {c['dataset']}, {_images(c)}",
        "",
        f"Fitted on {c['dataset']} validation ({c['fields']['validation']} fields, "
        f"{c['errors']['validation']} wrong); reported on test ({c['fields']['test']} fields, "
        f"{c['errors']['test']} wrong). Answer `{c['answer_model']}`, second reading "
        f"`{c['second_model']}`, OCR {c['ocr_engine']}. Commit `{c['commit']}`, {c['date']}.",
        "",
        "### Operating points (thresholds chosen on validation, applied to test)",
        "",
        "| Target accuracy | Fields auto-accepted | Accuracy of accepted (95% CI) "
        "| Errors let through | Receipts fully straight-through | Of those, all right |",
        "|---|---|---|---|---|---|",
    ]
    for p in c["operating_points"]:
        if p["threshold"] is None:
            lines.append(f"| {pct(p['target_accuracy'])} | not reachable on validation | | | | |")
            continue
        low, high = p["accepted_accuracy_95ci"]
        lines.append(
            f"| {pct(p['target_accuracy'])} | {pct(p['coverage'])} "
            f"| {pct(p['accepted_accuracy'], 2)} ({pct(low)} to {pct(high, 2)}) "
            f"| {p['accepted_errors']} | {pct(p['straight_through_rate'])} "
            f"({p['straight_through_documents']}) | {p['straight_through_all_right']} |"
        )
    lines += [
        "",
        "### Scorers compared on test",
        "",
        "| Scorer | AURC (lower is better) | Expected calibration error | Brier score |",
        "|---|---|---|---|",
    ]
    for s in c["scorers"]:
        lines.append(f"| {s['scorer']} | {s['aurc']:.4f} | {s['ece']:.4f} | {s['brier']:.4f} |")
    lines += [
        "",
        "### What each signal says on test",
        "",
        "| Fields where | Fields | Wrong | Accuracy |",
        "|---|---|---|---|",
    ]
    for row in c["signals_on_test"]:
        lines.append(
            f"| {row['signal']} | {row['fields']} | {row['errors']} | {pct(row['accuracy'])} |"
        )
    return lines


def render(results_dir: Path) -> str:
    lines = [
        "# Evaluation results",
        "",
        "Generated by `uv run python -m evals.run` and `uv run python -m evals.calibrate`. "
        "Do not edit by hand.",
        "",
        *render_extraction(_extraction_results(results_dir)),
    ]
    for confidence in _confidence_results(results_dir):
        lines += ["", *render_confidence(confidence)]
    return "\n".join(lines) + "\n"


def summary(results_dir: Path) -> dict[str, Any]:
    metrics: list[dict[str, Any]] = []
    for r in _extraction_results(results_dir):
        a = r["aggregate"]
        split = _key(r["dataset"]["split"], r["dataset"].get("variant"))
        common = {
            "model": r["model"]["configured"],
            "dataset": f"{r['dataset']['name']}:{split}",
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
    for confidence in _confidence_results(results_dir):
        split = _key(confidence["report_split"], confidence.get("variant"))
        common = {
            "dataset": f"{confidence['dataset']}:{split}",
            "date": confidence["date"],
            "commit": confidence["commit"],
        }
        for p in confidence["operating_points"]:
            if p["threshold"] is None:
                continue
            target = f"{p['target_accuracy'] * 100:g}"
            metrics += [
                {
                    "metric": f"field_coverage_at_{target}pct",
                    "value": p["coverage"],
                    "unit": "ratio",
                    **common,
                },
                {
                    "metric": f"straight_through_rate_at_{target}pct",
                    "value": p["straight_through_rate"],
                    "unit": "ratio",
                    **common,
                },
            ]
    return {"project": "fieldwise", "metrics": metrics}


def write_all(results_dir: Path) -> None:
    (results_dir / "summary.json").write_text(
        json.dumps(summary(results_dir), indent=2) + "\n", encoding="utf-8"
    )
    (results_dir.parent / "RESULTS.md").write_text(render(results_dir), encoding="utf-8")
