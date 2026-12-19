from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from fieldwise.pipeline.normalize import normalize_amount, normalize_quantity


def _group(value: int, separator: str) -> str:
    return f"{value:,}".replace(",", separator)


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("60.000", "60000"),
        ("60,000", "60000"),
        ("60000", "60000"),
        ("5.455", "5455"),
        ("1.234.567", "1234567"),
        ("12.50", "12.5"),
        ("60,000.00", "60000"),
        ("1.234,56", "1234.56"),
        ("Rp 24.000", "24000"),
        ("Rp. 24.000,-", "24000"),
        ("IDR 1,500", "1500"),
        ("$12.99", "12.99"),
        ("-60.000", "-60000"),
        ("60.000-", "-60000"),
        ("(4,000)", "-4000"),
        ("0", "0"),
        ("-0", "0"),
        (" 7 500 ", "7500"),
    ],
)
def test_printed_amounts_normalise_to_their_value(printed: str, expected: str) -> None:
    assert normalize_amount(printed) == Decimal(expected)


@pytest.mark.parametrize("printed", [None, "", "-", "Rp", "N/A", "---"])
def test_text_without_digits_is_not_an_amount(printed: str | None) -> None:
    assert normalize_amount(printed) is None


@given(value=st.integers(min_value=0, max_value=10**12), separator=st.sampled_from([".", ",", ""]))
def test_thousands_separators_never_change_the_value(value: int, separator: str) -> None:
    printed = _group(value, separator) if separator else str(value)

    assert normalize_amount(printed) == value


@given(
    value=st.integers(min_value=1, max_value=10**9), cents=st.integers(min_value=0, max_value=99)
)
def test_two_digit_fractions_are_decimals(value: int, cents: int) -> None:
    expected = Decimal(value) + Decimal(cents) / 100

    assert normalize_amount(f"{_group(value, ',')}.{cents:02d}") == expected
    assert normalize_amount(f"{_group(value, '.')},{cents:02d}") == expected


@given(value=st.integers(min_value=1, max_value=10**9))
def test_a_minus_sign_negates_whichever_side_it_is_on(value: int) -> None:
    printed = _group(value, ".")

    assert normalize_amount(f"-{printed}") == -value
    assert normalize_amount(f"{printed}-") == -value


@pytest.mark.parametrize(
    ("printed", "expected"),
    [("2", "2"), ("2.00", "2"), ("2x", "2"), ("x 3", "3"), ("1,5", "1.5"), ("0", "0")],
)
def test_quantities(printed: str, expected: str) -> None:
    assert normalize_quantity(printed) == Decimal(expected)


@pytest.mark.parametrize("printed", [None, "", "pcs"])
def test_text_without_digits_is_not_a_quantity(printed: str | None) -> None:
    assert normalize_quantity(printed) is None
