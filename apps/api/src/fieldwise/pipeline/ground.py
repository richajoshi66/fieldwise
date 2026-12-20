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

from fieldwise.pipeline.normalize import normalize_amount, normalize_code, normalize_text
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


def ground_text(value: str | None, lines: Sequence[OcrLine], *, words: bool) -> Grounding | None:
    """The evidence for a code, date or name among ``lines``, or ``None`` if there is none.

    With ``words``, the value's words must appear in order in a line, case and
    punctuation aside (``Port Klang`` in ``POL: PORT KLANG, MY``). Without, only
    letters and digits are compared, so an identifier that OCR splits into
    pieces (``MSKU 123456 7``) still matches.
    """
    normalise = normalize_text if words else normalize_code
    target = normalise(value)
    if target is None:
        return None
    if words:
        hits = [i for i, line in enumerate(lines) if f" {target} " in f" {normalise(line.text)} "]
    else:
        hits = [i for i, line in enumerate(lines) if target in (normalise(line.text) or "")]
    if not hits:
        return None
    best = max(hits, key=lambda index: lines[index].score)
    return Grounding(best, lines[best].box, lines[best].score, len(hits))


def ground_value(kind: str, value: str | None, lines: Sequence[OcrLine]) -> Grounding | None:
    """Ground a value by its kind: amounts by value, names by words, the rest by characters."""
    if kind == "amount":
        return ground_amount(value, lines)
    return ground_text(value, lines, words=kind == "text")


def page_has_amounts(lines: Sequence[OcrLine]) -> bool:
    """Whether OCR read any amount at all. If not, "not printed" answers cannot be checked."""
    return any(amounts_in(line.text) for line in lines)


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
