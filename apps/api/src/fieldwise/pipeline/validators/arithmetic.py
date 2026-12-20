"""Arithmetic checks that a receipt's amounts are consistent with each other.

Each check names the fields it involves and either passes, fails, or is skipped
because a value it needs was not extracted. A pass is evidence that every field
involved is right; a failure says at least one of them is wrong, not which.

Receipts disagree about what a total includes. Prices may include tax or not,
and a service charge may or may not be added. So the total check accepts the
subtotal plus any combination of the discount (subtracted), service charge and
tax. Line-item prices may also include tax, so items are checked against the
subtotal or, failing that, the total.

Printed sums are rounded: tax is computed to the unit and the total rounded up
or down (18,181 + 1,818 printed as 20,000). Two amounts therefore match when
they differ by at most 0.2% of the larger, or by one unit. A value read into
the wrong field is almost always far further off than that.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from typing import Literal

from fieldwise.pipeline.normalize import normalize_amount
from fieldwise.pipeline.receipt import AMOUNT_FIELDS, ReceiptExtraction

Status = Literal["pass", "fail", "skip"]
FieldSignal = Literal["pass", "fail", "none"]


@dataclass(frozen=True)
class Check:
    name: str
    fields: tuple[str, ...]
    status: Status


ROUNDING = Decimal("0.002")


def matches(computed: Decimal, printed: Decimal) -> bool:
    """Equal up to printing rounding: 0.2% of the larger amount, or one unit."""
    allowed = max(Decimal(1), ROUNDING * max(abs(computed), abs(printed)))
    return abs(computed - printed) <= allowed


def _amounts(extraction: ReceiptExtraction) -> dict[str, Decimal | None]:
    return {name: normalize_amount(getattr(extraction, name)) for name in AMOUNT_FIELDS}


def items_sum(extraction: ReceiptExtraction) -> Check:
    """Line-item prices add up to the subtotal or, when prices include tax, to the total."""
    values = _amounts(extraction)
    targets = tuple(name for name in ("subtotal_price", "total_price") if values[name] is not None)
    known = [
        p for p in (normalize_amount(item.price) for item in extraction.items) if p is not None
    ]
    if not known or not targets:
        return Check("items_sum", targets, "skip")
    for name in targets:
        target = values[name]
        if target is not None and matches(sum(known, Decimal(0)), target):
            return Check("items_sum", (name,), "pass")
    return Check("items_sum", targets, "fail")


def total_from_subtotal(extraction: ReceiptExtraction) -> Check:
    """The total equals the subtotal adjusted by some of the discount, service and tax."""
    values = _amounts(extraction)
    subtotal, total = values["subtotal_price"], values["total_price"]
    discount = values["discount_price"]
    candidates: dict[str, Decimal | None] = {
        "discount_price": -abs(discount) if discount is not None else None,
        "service_price": values["service_price"],
        "tax_price": values["tax_price"],
    }
    adjustments = {name: value for name, value in candidates.items() if value}
    base = ("subtotal_price", "total_price")
    if subtotal is None or total is None:
        return Check("total_from_subtotal", (*base, *adjustments), "skip")
    # Smallest combinations first: a pass vouches only for the fields it used.
    for size in range(len(adjustments) + 1):
        for chosen in combinations(adjustments, size):
            if matches(subtotal + sum((adjustments[name] for name in chosen), Decimal(0)), total):
                return Check("total_from_subtotal", (*base, *chosen), "pass")
    return Check("total_from_subtotal", (*base, *adjustments), "fail")


def change_from_cash(extraction: ReceiptExtraction) -> Check:
    """Cash tendered minus the total is the change given."""
    values = _amounts(extraction)
    fields = ("cash_price", "total_price", "change_price")
    cash, total, change = (values[name] for name in fields)
    if cash is None or total is None or change is None:
        return Check("change_from_cash", fields, "skip")
    status: Status = "pass" if matches(cash - total, abs(change)) else "fail"
    return Check("change_from_cash", fields, status)


def receipt_checks(extraction: ReceiptExtraction) -> list[Check]:
    return [items_sum(extraction), total_from_subtotal(extraction), change_from_cash(extraction)]


def field_signals(checks: Sequence[Check], fields: Sequence[str]) -> Mapping[str, FieldSignal]:
    """Per field: ``pass`` if a check involving it passed, ``fail`` if only failures, or ``none``.

    A single passing check outweighs failures: a value that makes one equation
    balance is very likely right, while a failure may be caused by another field.
    """
    signals: dict[str, FieldSignal] = {}
    for name in fields:
        statuses = {c.status for c in checks if name in c.fields and c.status != "skip"}
        signals[name] = "pass" if "pass" in statuses else ("fail" if statuses else "none")
    return signals
