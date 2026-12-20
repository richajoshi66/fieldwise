"""Find the printed evidence for an extracted amount on the page.

The model is asked to copy amounts as printed. Grounding checks that the value
actually appears in independent OCR of the same page and returns where. A value
that cannot be found is not necessarily wrong (OCR misses things too), but it
is a signal worth having: a model that invents a number cannot ground it.

Amounts are compared after normalisation and without sign, because a discount
printed as ``-5.000`` is often read by OCR as ``5.000`` with the minus lost.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from fieldwise.pipeline.normalize import normalize_amount
from fieldwise.pipeline.page import Box, OcrLine

# A run of digits that may contain separators, such as 60.000 or 1,234.50.
_NUMBER = re.compile(r"\d(?:[\d.,]*\d)?")


@dataclass(frozen=True)
class Grounding:
    """Where an amount was found: the best-scoring line that contains it."""

    line_index: int
    box: Box
    ocr_score: float
    occurrences: int


def amounts_in(text: str) -> list[Decimal]:
    """Every amount printed in a line of text, without sign."""
    values = (normalize_amount(match) for match in _NUMBER.findall(text))
    return [abs(v) for v in values if v is not None]


def ground_amount(value: str | None, lines: Sequence[OcrLine]) -> Grounding | None:
    """The evidence for ``value`` among ``lines``, or ``None`` if there is none."""
    target = normalize_amount(value)
    if target is None:
        return None
    target = abs(target)

    hits = [index for index, line in enumerate(lines) if target in amounts_in(line.text)]
    if not hits:
        return None
    best = max(hits, key=lambda index: lines[index].score)
    return Grounding(best, lines[best].box, lines[best].score, len(hits))
