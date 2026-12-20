"""Check digits: cheap, exact tests that a transcribed identifier is internally consistent.

ISO 6346 container numbers are four letters (a three-letter owner code and an
equipment category: U, J or Z), six serial digits and a check digit. Each of the
first ten characters is given a value (digits as themselves; letters from 10
upwards, skipping multiples of 11), weighted by 2 to the power of its position,
summed, taken modulo 11 and then modulo 10.

A misread character changes the check digit in all but a small share of cases,
so a passing check is strong evidence the number was read correctly.
"""

import re

from fieldwise.pipeline.normalize import normalize_code

_CONTAINER = re.compile(r"^[A-Z]{3}[UJZ]\d{7}$")


def _letter_values() -> dict[str, int]:
    values: dict[str, int] = {}
    value = 10
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        if value % 11 == 0:
            value += 1
        values[letter] = value
        value += 1
    return values


_LETTER_VALUES = _letter_values()


def iso6346_check_digit(first_ten: str) -> int:
    """The check digit for an owner code, category and serial number such as ``CSQU305438``."""
    if not re.fullmatch(r"[A-Z]{4}\d{6}", first_ten):
        raise ValueError(f"not an owner code, category and serial number: {first_ten!r}")
    total = sum(
        (_LETTER_VALUES[char] if char.isalpha() else int(char)) * 2**position
        for position, char in enumerate(first_ten)
    )
    return total % 11 % 10


def is_valid_container_number(text: str | None) -> bool:
    code = normalize_code(text)
    if code is None or not _CONTAINER.match(code):
        return False
    return iso6346_check_digit(code[:10]) == int(code[10])
