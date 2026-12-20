from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from fieldwise.pipeline.freight import (
    FREIGHT_FIELDS,
    FreightInvoiceExtraction,
    normalize_field,
    normalize_incoterm,
)
from fieldwise.pipeline.ground import ground_text, ground_value
from fieldwise.pipeline.normalize import normalize_code, normalize_date, normalize_text
from fieldwise.pipeline.page import Box, OcrLine
from fieldwise.pipeline.validators.arithmetic import field_signals
from fieldwise.pipeline.validators.checkdigits import (
    is_valid_container_number,
    iso6346_check_digit,
)
from fieldwise.pipeline.validators.freight import (
    container_check_digit,
    incoterm_charges,
    invoice_checks,
    items_sum,
    known_currency,
    total_from_charges,
    valid_date,
)

FULL = Box(0.0, 0.0, 1.0, 1.0)


def invoice(**fields: Any) -> FreightInvoiceExtraction:
    data: dict[str, Any] = dict.fromkeys(FREIGHT_FIELDS)
    data["items"] = fields.pop("items", [])
    data.update(fields)
    return FreightInvoiceExtraction.model_validate(data)


def item(amount: str | None) -> dict[str, str | None]:
    return {"description": "Goods", "quantity": "1", "unit_price": amount, "amount": amount}


# --- normalisation --------------------------------------------------------------------------


def test_codes_compare_on_letters_and_digits_only() -> None:
    assert normalize_code("msku 123456-7") == "MSKU1234567"
    assert normalize_code(" -/ ") is None
    assert normalize_code(None) is None


def test_text_compares_case_blind_with_punctuation_as_space() -> None:
    assert normalize_text("Rotterdam, NETHERLANDS") == "rotterdam netherlands"
    assert normalize_text("Port Klang (MYPKG)") == "port klang mypkg"
    assert normalize_text("--") is None
    assert normalize_text(None) is None


@pytest.mark.parametrize(
    "printed",
    ["2026-03-14", "14.03.2026", "14 March 2026", "14-Mar-2026", "March 14, 2026", "Mar. 14 2026"],
)
def test_unambiguous_date_styles_read_as_the_same_day(printed: str) -> None:
    assert normalize_date(printed) == date(2026, 3, 14)


@pytest.mark.parametrize("printed", ["03/04/2026", "31.02.2026", "14 Smarch 2026", "soon", None])
def test_ambiguous_impossible_or_unreadable_dates_give_none(printed: str | None) -> None:
    assert normalize_date(printed) is None


def test_an_incoterm_is_read_from_a_term_with_a_named_place() -> None:
    assert normalize_incoterm("CIF Rotterdam") == "CIF"
    assert normalize_incoterm("fob hamburg") == "FOB"
    assert normalize_incoterm("Delivered somewhere") is None
    assert normalize_incoterm(None) is None


def test_fields_normalise_by_their_kind() -> None:
    assert normalize_field("amount", "12.345,60") == Decimal("12345.60")
    assert normalize_field("date", "1 May 2025") == date(2025, 5, 1)
    assert normalize_field("text", "Santos, Brazil") == "santos brazil"
    assert normalize_field("incoterm", "DAP Busan") == "DAP"
    assert normalize_field("id", "abc 12") == "ABC12"


# --- check digits --------------------------------------------------------------------------


def test_iso6346_reference_number_validates() -> None:
    assert iso6346_check_digit("CSQU305438") == 3
    assert is_valid_container_number("CSQU3054383")
    assert is_valid_container_number("csqu 305438 3")


@pytest.mark.parametrize("text", ["CSQU3054384", "CSQX3054383", "CSQU305438", "", None])
def test_misread_or_malformed_container_numbers_fail(text: str | None) -> None:
    assert not is_valid_container_number(text)


def test_the_check_digit_needs_an_owner_code_category_and_serial() -> None:
    with pytest.raises(ValueError, match="owner code"):
        iso6346_check_digit("CSQ1305438")


@given(
    st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ", min_size=3, max_size=3),
    st.integers(min_value=0, max_value=999_999),
)
def test_a_number_built_with_its_check_digit_always_validates(owner: str, serial: int) -> None:
    first_ten = f"{owner}U{serial:06d}"

    assert is_valid_container_number(f"{first_ten}{iso6346_check_digit(first_ten)}")


@given(st.integers(min_value=0, max_value=999_999), st.integers(min_value=0, max_value=5))
def test_changing_one_serial_digit_is_caught_unless_the_digits_collide(
    serial: int, position: int
) -> None:
    first_ten = f"ABCU{serial:06d}"
    digits = list(first_ten)
    digits[4 + position] = str((int(digits[4 + position]) + 1) % 10)
    changed = "".join(digits)
    # A weighted sum that changes by less than 11 changes its remainder; only the
    # final "10 becomes 0" step can make two remainders share a check digit.
    original, other = iso6346_check_digit(first_ten), iso6346_check_digit(changed)
    assert original != other or {original, other} == {0}


# --- validators ------------------------------------------------------------------------------


def test_container_check_digit_passes_fails_or_skips() -> None:
    assert container_check_digit(invoice(container_number="CSQU 305438 3")).status == "pass"
    assert container_check_digit(invoice(container_number="CSQU3054388")).status == "fail"
    assert container_check_digit(invoice()).status == "skip"


def test_items_sum_to_the_subtotal() -> None:
    lines = [item("1,000.00"), item("250.50"), item(None)]

    assert items_sum(invoice(items=lines, subtotal="1,250.50")).status == "pass"
    assert items_sum(invoice(items=lines, subtotal="1,350.50")).status == "fail"
    assert items_sum(invoice(items=lines)).status == "skip"
    assert items_sum(invoice(subtotal="10.00")).status == "skip"


def test_total_is_the_subtotal_plus_the_charges_it_uses() -> None:
    cif = invoice(
        subtotal="1.000,00", freight_charge="50,00", insurance="4,62", total_amount="1.054,62"
    )
    freight_only = invoice(
        subtotal="1,000.00", freight_charge="50.00", insurance="4.62", total_amount="1,050.00"
    )

    assert total_from_charges(cif).status == "pass"
    assert total_from_charges(cif).fields == (
        "subtotal",
        "total_amount",
        "freight_charge",
        "insurance",
    )
    assert total_from_charges(freight_only).fields == ("subtotal", "total_amount", "freight_charge")
    assert total_from_charges(invoice(subtotal="1.00", total_amount="9.00")).status == "fail"
    assert total_from_charges(invoice(subtotal="1.00")).status == "skip"


@pytest.mark.parametrize(
    ("term", "freight", "insurance", "status"),
    [
        ("FOB Hamburg", None, None, "pass"),
        ("FOB Hamburg", "100.00", None, "fail"),
        ("CFR Busan", "100.00", None, "pass"),
        ("CIF Busan", "100.00", None, "fail"),
        ("CIF Busan", "100.00", "4.00", "pass"),
        ("DAP Sydney", "100.00", None, "pass"),
        ("EXW", None, "4.00", "fail"),
    ],
)
def test_charges_follow_the_delivery_term(
    term: str, freight: str | None, insurance: str | None, status: str
) -> None:
    check = incoterm_charges(invoice(incoterm=term, freight_charge=freight, insurance=insurance))

    assert check.status == status


def test_an_unknown_delivery_term_fails_on_its_own() -> None:
    check = incoterm_charges(invoice(incoterm="Delivered", freight_charge="1.00"))

    assert (check.status, check.fields) == ("fail", ("incoterm",))
    assert incoterm_charges(invoice()).status == "skip"


def test_currency_and_date_checks() -> None:
    assert known_currency(invoice(currency="usd")).status == "pass"
    assert known_currency(invoice(currency="US$")).status == "fail"
    assert known_currency(invoice()).status == "skip"
    assert valid_date(invoice(invoice_date="9 May 2026")).status == "pass"
    assert valid_date(invoice(invoice_date="05/09/2026")).status == "fail"
    assert valid_date(invoice()).status == "skip"


def test_invoice_checks_give_every_field_a_signal() -> None:
    extraction = invoice(
        container_number="CSQU3054383", currency="EUR", invoice_date="2026-01-02", incoterm="FOB"
    )

    signals = field_signals(invoice_checks(extraction), list(FREIGHT_FIELDS))

    assert signals["container_number"] == "pass"
    assert signals["incoterm"] == "pass"
    assert signals["port_of_loading"] == "none"


# --- grounding ------------------------------------------------------------------------------


def test_identifiers_ground_even_when_ocr_splits_them() -> None:
    lines = [OcrLine("CONTAINER", 0.9, FULL), OcrLine("CSQU 305438 3", 0.8, FULL)]

    found = ground_text("CSQU3054383", lines, words=False)

    assert found is not None
    assert found.line_index == 1
    assert ground_text("CSQU3054384", lines, words=False) is None
    assert ground_text(None, lines, words=False) is None


def test_names_ground_on_whole_words_only() -> None:
    lines = [OcrLine("POL: PORT KLANG, MY", 0.9, FULL), OcrLine("Rotterdamse weg 4", 0.9, FULL)]

    assert ground_text("Port Klang", lines, words=True) is not None
    assert ground_text("Rotterdam", lines, words=True) is None


def test_values_ground_by_their_kind() -> None:
    lines = [OcrLine("Invoice Total EUR 14.501,50", 0.9, FULL), OcrLine("15-Jul-2025", 0.9, FULL)]

    assert ground_value("amount", "14,501.50", lines) is not None
    assert ground_value("date", "15-Jul-2025", lines) is not None
    assert ground_value("text", "Hamburg", lines) is None
