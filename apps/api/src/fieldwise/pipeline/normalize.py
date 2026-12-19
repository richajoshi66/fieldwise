"""Normalise printed amounts and quantities so that equal values compare equal.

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


def normalize_quantity(text: str | None) -> Decimal | None:
    """A printed quantity such as ``2``, ``2.00``, ``2x`` or ``x 2``, or ``None``."""
    if text is None:
        return None
    match = re.search(r"\d+(?:[.,]\d+)?", text)
    if match is None:
        return None
    value = Decimal(match.group().replace(",", "."))
    return value.normalize() if value != 0 else Decimal(0)
