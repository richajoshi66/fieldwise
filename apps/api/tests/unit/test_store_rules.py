"""Pure rules of the store: state decisions, answer-key matching, storage keys."""

from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from fieldwise.core.settings import Settings
from fieldwise.store.files import InvalidKeyError, LocalFileStore, make_file_store
from fieldwise.store.views import matches
from fieldwise.store.workflow import document_status, field_status, rounded


@pytest.mark.parametrize(
    ("confidence", "threshold", "expected"),
    [
        (0.9, 0.9, "auto_accepted"),
        (Decimal("0.8999"), Decimal("0.9"), "needs_review"),
        (1.0, 0.0, "auto_accepted"),
        (0.0, 0.01, "needs_review"),
    ],
)
def test_a_field_is_accepted_when_its_confidence_reaches_the_threshold(
    confidence: float | Decimal, threshold: float | Decimal, expected: str
) -> None:
    assert field_status(confidence, threshold) == expected


def test_a_document_needs_review_while_any_field_does() -> None:
    assert document_status(["auto_accepted", "needs_review", "confirmed"]) == "needs_review"
    assert document_status(["auto_accepted", "corrected", "confirmed"]) == "completed"
    assert document_status([]) == "completed"


@given(st.floats(min_value=0, max_value=1))
def test_rounding_keeps_four_places_and_stays_a_probability(value: float) -> None:
    stored = rounded(value)
    assert Decimal(0) <= stored <= Decimal(1)
    assert abs(stored - Decimal(str(value))) <= Decimal("0.00005")
    assert -stored.as_tuple().exponent <= 4  # type: ignore[operator]


@pytest.mark.parametrize(
    ("kind", "value", "key", "expected"),
    [
        ("amount", "1,500.00", ["1500"], True),
        ("amount", "1,500.00", ["1600"], False),
        ("amount", None, [], True),  # nothing printed, nothing extracted
        ("amount", "5.00", [], False),  # nothing printed, something invented
        ("amount", "5.00", None, None),  # no answer key: unknown
        ("id", "csqu 305438-3", ["CSQU3054383"], True),
        ("incoterm", "cif", ["CIF"], True),
    ],
)
def test_a_value_is_compared_with_the_answer_key_after_normalising(
    kind: str, value: str | None, key: list[str] | None, expected: bool | None
) -> None:
    assert matches(kind, value, key) is expected


async def test_the_file_store_round_trips_and_reports_missing_files(tmp_path: Path) -> None:
    files = LocalFileStore(tmp_path)
    await files.put("pages/cord-test-000.jpg", b"image")
    assert await files.get("pages/cord-test-000.jpg") == b"image"
    await files.delete("pages/cord-test-000.jpg")
    assert await files.get("pages/cord-test-000.jpg") is None


@pytest.mark.parametrize(
    "key", ["../secrets", "pages/../../x", "/etc/passwd", "Pages/A.jpg", "pages//x", "", "a\\b"]
)
async def test_the_file_store_refuses_keys_that_could_escape_its_folder(
    tmp_path: Path, key: str
) -> None:
    files = LocalFileStore(tmp_path)
    with pytest.raises(InvalidKeyError):
        await files.put(key, b"x")
    with pytest.raises(InvalidKeyError):
        await files.get(key)


def test_the_store_is_chosen_by_settings_and_the_database_one_needs_sessions(
    tmp_path: Path,
) -> None:
    local = make_file_store(Settings(_env_file=None, storage_dir=tmp_path))
    assert isinstance(local, LocalFileStore)
    assert local.root == tmp_path
    with pytest.raises(ValueError, match="sessionmaker"):
        make_file_store(Settings(_env_file=None, file_store="database"))
