"""Score an extraction against ground truth. Pure functions, no I/O.

Each amount field on each receipt gets one of five outcomes:

    correct           printed, and extracted with the right value
    wrong             printed, but extracted with a different value
    missed            printed, but not extracted
    invented          not printed, but a value was extracted
    correctly_absent  not printed, and not extracted

"Invented" is counted separately because it is the failure that hurts most in
practice: a value that looks plausible and is not on the page.

Line items are matched on their normalised price as a multiset. Item names in
CORD are transcribed from noisy prints, so name matching is left for later.
"""

import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from evals.cord import Truth
from fieldwise.pipeline.normalize import normalize_amount
from fieldwise.pipeline.receipt import AMOUNT_FIELDS, ReceiptExtraction

Outcome = Literal["correct", "wrong", "missed", "invented", "correctly_absent"]
OUTCOMES: tuple[Outcome, ...] = ("correct", "wrong", "missed", "invented", "correctly_absent")


@dataclass(frozen=True)
class DocumentScore:
    fields: Mapping[str, Outcome]
    item_matches: int
    items_predicted: int
    items_true: int

    @property
    def all_amounts_right(self) -> bool:
        return all(o in ("correct", "correctly_absent") for o in self.fields.values())


def field_outcome(truth: Sequence[str], predicted: str | None) -> Outcome:
    expected = {v for v in (normalize_amount(t) for t in truth) if v is not None}
    value = normalize_amount(predicted)
    if not expected:
        return "correctly_absent" if value is None else "invented"
    if value is None:
        return "missed"
    return "correct" if value in expected else "wrong"


def _prices(values: Sequence[str | None]) -> Counter[Decimal]:
    return Counter(v for v in (normalize_amount(p) for p in values) if v is not None)


def score_document(truth: Truth, extraction: ReceiptExtraction) -> DocumentScore:
    fields = {
        name: field_outcome(truth.amounts.get(name, ()), getattr(extraction, name))
        for name in AMOUNT_FIELDS
    }
    true_prices = _prices([item.price for item in truth.items])
    predicted_prices = _prices([item.price for item in extraction.items])
    matches = sum((true_prices & predicted_prices).values())
    return DocumentScore(
        fields=fields,
        item_matches=matches,
        items_predicted=sum(predicted_prices.values()),
        items_true=sum(true_prices.values()),
    )


@dataclass(frozen=True)
class FieldSummary:
    counts: Mapping[Outcome, int]

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    @property
    def printed(self) -> int:
        return self.counts["correct"] + self.counts["wrong"] + self.counts["missed"]

    @property
    def accuracy(self) -> float:
        right = self.counts["correct"] + self.counts["correctly_absent"]
        return right / self.total if self.total else 0.0

    @property
    def accuracy_when_printed(self) -> float | None:
        return self.counts["correct"] / self.printed if self.printed else None


def summarise_fields(scores: Sequence[DocumentScore]) -> dict[str, FieldSummary]:
    summaries = {}
    for name in AMOUNT_FIELDS:
        counts = Counter(score.fields[name] for score in scores)
        summaries[name] = FieldSummary({outcome: counts[outcome] for outcome in OUTCOMES})
    return summaries


def item_f1(scores: Sequence[DocumentScore]) -> tuple[float, float, float]:
    """Micro-averaged precision, recall and F1 of line-item prices."""
    matches = sum(s.item_matches for s in scores)
    predicted = sum(s.items_predicted for s in scores)
    true = sum(s.items_true for s in scores)
    precision = matches / predicted if predicted else 0.0
    recall = matches / true if true else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def percentile(values: Sequence[float], pct: float) -> float:
    """Nearest-rank percentile; ``pct`` in (0, 100]."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * pct // 100))  # ceiling without floats drifting
    return ordered[int(rank) - 1]


def median(values: Sequence[float]) -> float:
    return statistics.median(values) if values else 0.0
