"""What an OCR engine tells us about a page: lines of text with boxes.

Coordinates are fractions of the page width and height, so they do not depend
on the resolution the page was rendered at. The OCR engine itself lives outside
the pipeline; the pipeline only reads its output.
"""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Box:
    """An axis-aligned box with every coordinate in [0, 1]."""

    x0: float
    y0: float
    x1: float
    y1: float

    def __post_init__(self) -> None:
        if not (0.0 <= self.x0 <= self.x1 <= 1.0 and 0.0 <= self.y0 <= self.y1 <= 1.0):
            raise ValueError(f"box outside the page or inverted: {self}")

    @classmethod
    def from_points(
        cls, points: Sequence[tuple[float, float]], width: float, height: float
    ) -> "Box":
        """The page-relative bounding box of pixel points, clamped to the page."""
        if not points or width <= 0 or height <= 0:
            raise ValueError("need at least one point and a positive page size")

        def clamp(value: float) -> float:
            return min(1.0, max(0.0, value))

        xs = [clamp(x / width) for x, _ in points]
        ys = [clamp(y / height) for _, y in points]
        return cls(min(xs), min(ys), max(xs), max(ys))


@dataclass(frozen=True)
class OcrLine:
    text: str
    score: float
    box: Box
