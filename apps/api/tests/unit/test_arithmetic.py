from decimal import Decimal
from typing import Any

import pytest

from fieldwise.pipeline.receipt import AMOUNT_FIELDS, ReceiptExtraction
from fieldwise.pipeline.validators.arithmetic import (
    Check,
    change_from_cash,
    field_signals,
    items_sum,
    matches,
    receipt_checks,
    total_from_subtotal,
)


def receipt(*prices: str | None, **amounts: str) -> ReceiptExtraction:
    data: dict[str, Any] = dict.fromkeys(AMOUNT_FIELDS)
    data.update(amounts)
    data["items"] = [
        {"name": f"item {i}", "quantity": "1", "price": p} for i, p in enumerate(prices)
    ]
    return ReceiptExtraction.model_validate(data)


def test_items_that_sum_to_the_subtotal_pass() -> None:
    check = items_sum(receipt("20.000", "15,000", subtotal_price="35.000"))

    assert check == Check("items_sum", ("subtotal_price",), "pass")


def test_items_are_checked_against_the_total_when_no_subtotal_is_printed() -> None:
    check = items_sum(receipt("20.000", None, total_price="25.000"))

    assert check == Check("items_sum", ("total_price",), "fail")


def test_tax_inclusive_item_prices_are_checked_against_the_total() -> None:
    check = items_sum(receipt("20,000", subtotal_price="18,181", total_price="20,000"))

    assert check == Check("items_sum", ("total_price",), "pass")


def test_items_matching_neither_subtotal_nor_total_fail_both() -> None:
    check = items_sum(receipt("5,000", subtotal_price="18,181", total_price="20,000"))

    assert check == Check("items_sum", ("subtotal_price", "total_price"), "fail")


@pytest.mark.parametrize(
    ("computed", "printed", "expected"),
    [
        ("19999", "20000", True),  # one unit
        ("29972", "30000", True),  # within 0.2%
        ("364999.68", "365000", True),
        ("29500", "30000", False),  # 1.7%: a different amount, not rounding
        ("1750", "1800", False),
    ],
)
def test_amounts_match_up_to_printing_rounding(computed: str, printed: str, expected: bool) -> None:
    assert matches(Decimal(computed), Decimal(printed)) is expected


def test_items_sum_is_skipped_without_prices_or_a_target() -> None:
    assert items_sum(receipt(None, subtotal_price="1")).status == "skip"
    assert items_sum(receipt("10")).status == "skip"


@pytest.mark.parametrize(
    ("amounts", "status", "fields"),
    [
        # tax added on top
        (
            {"subtotal_price": "100", "tax_price": "10", "total_price": "110"},
            "pass",
            ("subtotal_price", "total_price", "tax_price"),
        ),
        # tax already included: the pass does not vouch for the tax value
        (
            {"subtotal_price": "100", "tax_price": "9", "total_price": "100"},
            "pass",
            ("subtotal_price", "total_price"),
        ),
        # discount printed negative or positive is subtracted either way
        (
            {
                "subtotal_price": "100",
                "discount_price": "-20",
                "service_price": "5",
                "total_price": "85",
            },
            "pass",
            ("subtotal_price", "total_price", "discount_price", "service_price"),
        ),
        (
            {"subtotal_price": "100", "tax_price": "10", "total_price": "120"},
            "fail",
            ("subtotal_price", "total_price", "tax_price"),
        ),
        ({"total_price": "120"}, "skip", ("subtotal_price", "total_price")),
    ],
)
def test_total_from_subtotal(amounts: dict[str, str], status: str, fields: tuple[str, ...]) -> None:
    check = total_from_subtotal(receipt(**amounts))

    assert (check.status, check.fields) == (status, fields)


@pytest.mark.parametrize(
    ("amounts", "status"),
    [
        ({"cash_price": "50.000", "total_price": "20.000", "change_price": "30.000"}, "pass"),
        ({"cash_price": "50.000", "total_price": "20.000", "change_price": "-30.000"}, "pass"),
        ({"cash_price": "50.000", "total_price": "20.000", "change_price": "3.000"}, "fail"),
        ({"cash_price": "50.000", "total_price": "20.000"}, "skip"),
    ],
)
def test_change_from_cash(amounts: dict[str, str], status: str) -> None:
    assert change_from_cash(receipt(**amounts)).status == status


def test_receipt_checks_runs_every_check() -> None:
    names = [c.name for c in receipt_checks(receipt())]

    assert names == ["items_sum", "total_from_subtotal", "change_from_cash"]


def test_one_passing_check_outweighs_a_failing_one() -> None:
    checks = [
        Check("a", ("total_price", "cash_price"), "fail"),
        Check("b", ("total_price",), "pass"),
        Check("c", ("tax_price",), "skip"),
    ]

    signals = field_signals(checks, ["total_price", "cash_price", "tax_price", "change_price"])

    assert signals == {
        "total_price": "pass",
        "cash_price": "fail",
        "tax_price": "none",
        "change_price": "none",
    }
