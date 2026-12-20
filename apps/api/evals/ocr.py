"""Independent OCR of the evaluation images, computed once and committed.

Grounding needs OCR that the language model did not produce. CORD ships word
boxes, but only for the words its annotators labelled, so grounding against
them would quietly use the answer key. RapidOCR (Apache-2.0, PP-OCR models on
ONNX Runtime) reads the same JPEG the model saw.

From ``apps/api``::

    uv run --group ocr python -m evals.ocr --split test [--variant mild]

The engine is an optional dependency group: replays read the committed JSON.
"""

import argparse
import functools
import io
import json
import sys
from collections.abc import Iterator, Sequence
from importlib import metadata
from pathlib import Path
from typing import Any

from PIL import Image

from evals import cord, degrade
from fieldwise.pipeline.page import Box, OcrLine

EVALS_DIR = Path(__file__).resolve().parent
OCR_DIR = EVALS_DIR / "ocr"


def lines_to_json(lines: Sequence[OcrLine], engine: str) -> str:
    record = {
        "engine": engine,
        "lines": [
            {
                "text": line.text,
                "score": round(line.score, 4),
                "box": [round(v, 4) for v in (line.box.x0, line.box.y0, line.box.x1, line.box.y1)],
            }
            for line in lines
        ],
    }
    return json.dumps(record, indent=1, ensure_ascii=False) + "\n"


def load_lines(directory: Path, sample_id: str) -> list[OcrLine]:
    data: dict[str, Any] = json.loads((directory / f"{sample_id}.json").read_text("utf-8"))
    return [
        OcrLine(str(line["text"]), float(line["score"]), Box(*map(float, line["box"])))
        for line in data["lines"]
    ]


@functools.cache
def _engine() -> Any:
    from rapidocr import RapidOCR  # optional dependency group "ocr"

    return RapidOCR()


def run_engine(image_jpeg: bytes) -> list[OcrLine]:
    with Image.open(io.BytesIO(image_jpeg)) as image:
        width, height = image.size
    result = _engine()(image_jpeg)
    if result.boxes is None:
        return []
    return [
        OcrLine(str(text), float(score), Box.from_points([(x, y) for x, y in box], width, height))
        for box, text, score in zip(result.boxes.tolist(), result.txts, result.scores, strict=True)
    ]


def _images(args: argparse.Namespace) -> tuple[str, Iterator[tuple[str, bytes]]]:
    if args.dataset == "freight":
        from evals.freight import dataset as freight  # imports the renderer only when needed

        samples = freight.load(args.split)
        return freight.dataset_key(args.split), ((s.id, s.image_jpeg) for s in samples)
    cord_samples = cord.load(args.split, args.cache, variant=args.variant)
    return cord.dataset_key(args.split, args.variant), ((s.id, s.image_jpeg) for s in cord_samples)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run OCR over an evaluation split")
    parser.add_argument("--dataset", default="cord", choices=["cord", "freight"])
    parser.add_argument("--split", default="test", choices=["test", "validation"])
    parser.add_argument("--variant", choices=sorted(degrade.PROFILES), default=None)
    parser.add_argument("--cache", type=Path, default=EVALS_DIR.parent / ".cache/datasets/cord-v2")
    args = parser.parse_args(argv)

    engine = f"rapidocr {metadata.version('rapidocr')}"
    key, images = _images(args)
    out_dir = OCR_DIR / key
    out_dir.mkdir(parents=True, exist_ok=True)
    for sample_id, image_jpeg in images:
        target = out_dir / f"{sample_id}.json"
        if target.exists():
            continue
        target.write_text(lines_to_json(run_engine(image_jpeg), engine), encoding="utf-8")
        print(sample_id, file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
