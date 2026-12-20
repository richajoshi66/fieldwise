"""Normalise printed values so that equal values compare equal.

Amounts, quantities, codes, free text and dates each have their own rules.
The amount rules come first.

Receipts print the same amount many ways: ``60.000``, ``60,000``, ``60000``,
``Rp 60.000,-``, ``60,000.00``. The rules:

* A separator followed by exactly two digits at the end is a decimal mark.
  Every other ``.`` or ``,`` is a thousands separator. So ``5.455`` is 5455,
  ``12.50`` is 12.5 and ``1.234,56`` is 1234.56.
* A leading or trailing minus sign, or surrounding parentheses, make it negative.
* Currency labels and a trailing ``,-`` (an "and no cents" mark) are ignored.
* Anything without a digit is not an amount, and gives ``None``.

These rules suit currencies with two-digit minor units or none. A three-digit
minor unit (Kuwaiti dinar, for example) would be misread as thousands; that is
an accepted limit, recorded here rather than discovered later.
"""

import re
from datetime import date
from decimal import Decimal

_TRAILING_DECIMAL = re.compile(r"^(?P<whole>.*?)[.,](?P<fraction>\d{2})$")
_NO_CENTS_MARK = re.compile(r"[.,]-$")
_CURRENCY = re.compile(r"(?i)\b(rp|idr|usd|eur|inr|rs)\b\.?|[$€£₹]")


def normalize_amount(text: str | None) -> Decimal | None:
    """The numeric value of a printed amount, or ``None`` if it has none."""
    if text is None:
        return None
    raw = _CURRENCY.sub("", text).replace(" ", "").strip()
    raw = _NO_CENTS_MARK.sub("", raw)
    if not any(char.isdigit() for char in raw):
        return None

    negative = (
        raw.startswith("-") or raw.endswith("-") or (raw.startswith("(") and raw.endswith(")"))
    )
    body = raw.strip("-()+")

    match = _TRAILING_DECIMAL.match(body)
    if match:
        whole_digits = re.sub(r"\D", "", match["whole"]) or "0"
        value = Decimal(f"{whole_digits}.{match['fraction']}")
    else:
        value = Decimal(re.sub(r"\D", "", body))

    value = value.normalize() if value != 0 else Decimal(0)
    return -value if negative and value != 0 else value


def normalize_code(text: str | None) -> str | None:
    """A code compared on its letters and digits: ``msku 123456-7`` is ``MSKU1234567``."""
    if text is None:
        return None
    compact = re.sub(r"[^0-9A-Za-z]", "", text).upper()
    return compact or None


def normalize_text(text: str | None) -> str | None:
    """Free text, case-blind, punctuation as spaces: ``Rotterdam, NL`` is ``rotterdam nl``."""
    if text is None:
        return None
    words = re.sub(r"[^\w]+", " ", text.casefold()).split()
    return " ".join(words) or None


_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ),
        start=1,
    )
    for name in names
}
_DATE_PATTERNS = (
    # 2026-03-14
    (re.compile(r"^(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})$"), False),
    # 14.03.2026 (day first, as written in most of Europe)
    (re.compile(r"^(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>\d{4})$"), False),
    # 14 March 2026, 14-Mar-2026
    (re.compile(r"^(?P<d>\d{1,2})[ -](?P<m>[a-z]+)\.?[ -](?P<y>\d{4})$"), True),
    # March 14, 2026
    (re.compile(r"^(?P<m>[a-z]+)\.? (?P<d>\d{1,2}),? (?P<y>\d{4})$"), True),
)


def normalize_date(text: str | None) -> date | None:
    """A printed calendar date, or ``None`` if it is not one.

    Only unambiguous styles are read: ISO, day-first with dots, and dates with
    the month named. ``03/04/2026`` means different days in different countries
    and gives ``None`` rather than a guess.
    """
    if text is None:
        return None
    cleaned = " ".join(text.strip().casefold().split())
    for pattern, named_month in _DATE_PATTERNS:
        match = pattern.match(cleaned)
        if match is None:
            continue
        month = _MONTHS.get(match["m"]) if named_month else int(match["m"])
        if month is None:
            return None
        try:
            return date(int(match["y"]), month, int(match["d"]))
        except ValueError:
            return None
    return None


def normalize_quantity(text: str | None) -> Decimal | None:
    """A printed quantity such as ``2``, ``2.00``, ``2x`` or ``x 2``, or ``None``."""
    if text is None:
        return None
    match = re.search(r"\d+(?:[.,]\d+)?", text)
    if match is None:
        return None
    value = Decimal(match.group().replace(",", "."))
    return value.normalize() if value != 0 else Decimal(0)
