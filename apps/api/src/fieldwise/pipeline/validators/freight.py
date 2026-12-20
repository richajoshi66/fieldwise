"""Checks on an extracted commercial invoice. Each passes, fails or is skipped.

    container_check_digit  the container number carries a valid ISO 6346 check digit
    items_sum              the goods lines add up to the subtotal
    total_from_charges     the total is the subtotal plus some of freight and insurance
    incoterm_charges       the charges agree with the delivery term (below)
    known_currency         the currency is an ISO 4217 code in common use
    valid_date             the invoice date is a real calendar date in a readable style

Under Incoterms 2020 the seller pays main carriage for the C and D terms, and
insurance as well for CIF and CIP; under EXW, FCA, FAS and FOB the buyer pays
both. An invoice therefore shows a freight charge exactly when the seller pays
carriage, and insurance exactly under CIF or CIP. Real invoices sometimes fold
these costs into the goods price; a failure is a reason to look, not proof.
"""

from decimal import Decimal
from itertools import combinations

from fieldwise.pipeline.freight import FreightInvoiceExtraction, normalize_incoterm
from fieldwise.pipeline.normalize import normalize_amount, normalize_code, normalize_date
from fieldwise.pipeline.validators.arithmetic import Check, Status, matches
from fieldwise.pipeline.validators.checkdigits import is_valid_container_number

SELLER_PAYS_CARRIAGE = frozenset({"CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DDP"})
SELLER_PAYS_INSURANCE = frozenset({"CIF", "CIP"})
CURRENCIES = frozenset(
    {"AED", "AUD", "CAD", "CHF", "CNY", "DKK", "EUR", "GBP", "HKD", "INR", "JPY", "KRW",
     "MXN", "MYR", "NOK", "NZD", "SEK", "SGD", "THB", "USD", "VND", "ZAR"}
)  # fmt: skip


def _status(ok: bool) -> Status:
    return "pass" if ok else "fail"


def container_check_digit(extraction: FreightInvoiceExtraction) -> Check:
    fields = ("container_number",)
    if extraction.container_number is None:
        return Check("container_check_digit", fields, "skip")
    return Check(
        "container_check_digit",
        fields,
        _status(is_valid_container_number(extraction.container_number)),
    )


def items_sum(extraction: FreightInvoiceExtraction) -> Check:
    subtotal = normalize_amount(extraction.subtotal)
    amounts = [normalize_amount(item.amount) for item in extraction.items]
    known = [a for a in amounts if a is not None]
    if subtotal is None or not known:
        return Check("items_sum", ("subtotal",), "skip")
    return Check("items_sum", ("subtotal",), _status(matches(sum(known, Decimal(0)), subtotal)))


def total_from_charges(extraction: FreightInvoiceExtraction) -> Check:
    subtotal = normalize_amount(extraction.subtotal)
    total = normalize_amount(extraction.total_amount)
    charges = {
        name: value
        for name in ("freight_charge", "insurance")
        if (value := normalize_amount(getattr(extraction, name)))
    }
    base = ("subtotal", "total_amount")
    if subtotal is None or total is None:
        return Check("total_from_charges", (*base, *charges), "skip")
    for size in range(len(charges) + 1):
        for chosen in combinations(charges, size):
            if matches(subtotal + sum((charges[name] for name in chosen), Decimal(0)), total):
                return Check("total_from_charges", (*base, *chosen), "pass")
    return Check("total_from_charges", (*base, *charges), "fail")


def incoterm_charges(extraction: FreightInvoiceExtraction) -> Check:
    fields = ("incoterm", "freight_charge", "insurance")
    term = normalize_incoterm(extraction.incoterm)
    if extraction.incoterm is None:
        return Check("incoterm_charges", fields, "skip")
    if term is None:
        return Check("incoterm_charges", ("incoterm",), "fail")
    freight = normalize_amount(extraction.freight_charge) is not None
    insurance = normalize_amount(extraction.insurance) is not None
    ok = freight == (term in SELLER_PAYS_CARRIAGE) and insurance == (term in SELLER_PAYS_INSURANCE)
    return Check("incoterm_charges", fields, _status(ok))


def known_currency(extraction: FreightInvoiceExtraction) -> Check:
    if extraction.currency is None:
        return Check("known_currency", ("currency",), "skip")
    return Check(
        "known_currency", ("currency",), _status(normalize_code(extraction.currency) in CURRENCIES)
    )


def valid_date(extraction: FreightInvoiceExtraction) -> Check:
    if extraction.invoice_date is None:
        return Check("valid_date", ("invoice_date",), "skip")
    return Check(
        "valid_date",
        ("invoice_date",),
        _status(normalize_date(extraction.invoice_date) is not None),
    )


def invoice_checks(extraction: FreightInvoiceExtraction) -> list[Check]:
    return [
        container_check_digit(extraction),
        items_sum(extraction),
        total_from_charges(extraction),
        incoterm_charges(extraction),
        known_currency(extraction),
        valid_date(extraction),
    ]
