"""OCR engines: read a page into lines of text with boxes.

Grounding needs OCR the language model did not produce. The service and the
evaluations use the same engine, RapidOCR (Apache-2.0, PP-OCR models on ONNX
Runtime), so a confidence model fitted on evaluation OCR sees the same kind of
lines in production. It is an optional dependency group (``ocr``): without it the
service can run with ``NoOcr``, which grounds nothing, so confidence drops and
more fields go to review instead of being accepted on weaker evidence.
"""

import asyncio
import functools
import io
from collections.abc import Sequence
from typing import Any, Literal, Protocol

from PIL import Image

from fieldwise.pipeline.page import Box, OcrLine

EngineName = Literal["rapidocr", "none"]


class OcrEngine(Protocol):
    name: str

    async def read(self, image_jpeg: bytes) -> list[OcrLine]: ...


def lines_from_result(
    boxes: Sequence[Sequence[Sequence[float]]],
    texts: Sequence[str],
    scores: Sequence[float],
    width: int,
    height: int,
) -> list[OcrLine]:
    """Convert pixel quadrilaterals into page-relative lines."""
    return [
        OcrLine(str(text), float(score), Box.from_points([(x, y) for x, y in box], width, height))
        for box, text, score in zip(boxes, texts, scores, strict=True)
    ]


@functools.cache
def _rapidocr() -> Any:  # pragma: no cover - needs the optional "ocr" group
    from rapidocr import RapidOCR

    return RapidOCR()


def read_with_rapidocr(image_jpeg: bytes) -> list[OcrLine]:  # pragma: no cover - optional group
    """Run RapidOCR on a JPEG. Blocking: call it from a worker thread."""
    with Image.open(io.BytesIO(image_jpeg)) as image:
        width, height = image.size
    result = _rapidocr()(image_jpeg)
    if result.boxes is None:
        return []
    return lines_from_result(result.boxes.tolist(), result.txts, result.scores, width, height)


class RapidOcrEngine:
    name = "rapidocr"

    async def read(self, image_jpeg: bytes) -> list[OcrLine]:  # pragma: no cover - optional
        return await asyncio.to_thread(read_with_rapidocr, image_jpeg)


class NoOcr:
    name = "none"

    async def read(self, image_jpeg: bytes) -> list[OcrLine]:  # noqa: ARG002 - the protocol
        return []


def make_ocr_engine(name: EngineName) -> OcrEngine:
    return RapidOcrEngine() if name == "rapidocr" else NoOcr()
