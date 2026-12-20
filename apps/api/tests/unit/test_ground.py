from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from fieldwise.pipeline.ground import amounts_in, ground_amount, page_has_amounts
from fieldwise.pipeline.page import Box, OcrLine

FULL = Box(0.0, 0.0, 1.0, 1.0)


def line(text: str, score: float = 0.99, box: Box = FULL) -> OcrLine:
    return OcrLine(text, score, box)


def test_amounts_in_reads_every_number_in_a_line_without_sign() -> None:
    assert amounts_in("TOTAL (QtY 2.00 60.000") == [Decimal(2), Decimal(60000)]
    assert amounts_in("TOTAL DISC -60.000") == [Decimal(60000)]
    assert amounts_in("Kembalian") == []


def test_a_value_is_grounded_on_the_line_that_prints_it() -> None:
    lines = [line("TOTAL"), line("CASH 50.000", box=Box(0.1, 0.5, 0.9, 0.55))]

    found = ground_amount("50,000", lines)

    assert found is not None
    assert found.line_index == 1
    assert found.box == Box(0.1, 0.5, 0.9, 0.55)
    assert found.occurrences == 1


def test_the_sign_is_ignored_because_ocr_often_drops_it() -> None:
    assert ground_amount("-5.000", [line("Discount 5.000")]) is not None


def test_the_most_legible_of_several_occurrences_wins() -> None:
    lines = [line("20.000", 0.7), line("20.000", 0.98), line("TOTAL 20.000", 0.9)]

    found = ground_amount("20.000", lines)

    assert found is not None
    assert (found.line_index, found.ocr_score, found.occurrences) == (1, 0.98, 3)


@pytest.mark.parametrize("value", [None, "", "n/a"])
def test_no_value_has_no_grounding(value: str | None) -> None:
    assert ground_amount(value, [line("0 1 2 3")]) is None


def test_a_value_not_on_the_page_is_not_grounded() -> None:
    assert ground_amount("61.000", [line("TOTAL 60.000"), line("CASH 100.000")]) is None


def test_boxes_must_lie_on_the_page_and_not_be_inverted() -> None:
    with pytest.raises(ValueError, match="outside the page"):
        Box(0.5, 0.0, 0.4, 1.0)
    with pytest.raises(ValueError, match="outside the page"):
        Box(0.0, 0.0, 1.2, 1.0)
    with pytest.raises(ValueError, match="at least one point"):
        Box.from_points([], 100, 100)


coordinate = st.floats(min_value=-5000, max_value=5000, allow_nan=False)


@given(
    points=st.lists(st.tuples(coordinate, coordinate), min_size=1, max_size=8),
    width=st.floats(min_value=1, max_value=5000),
    height=st.floats(min_value=1, max_value=5000),
)
def test_a_box_from_ocr_points_never_leaves_the_page(
    points: list[tuple[float, float]], width: float, height: float
) -> None:
    box = Box.from_points(points, width, height)

    assert 0.0 <= box.x0 <= box.x1 <= 1.0
    assert 0.0 <= box.y0 <= box.y1 <= 1.0


def test_a_page_with_no_amounts_is_unreadable() -> None:
    assert not page_has_amounts([line("TOTAL"), line("thank you")])
    assert page_has_amounts([line("TOTAL"), line("20.000")])
    assert not page_has_amounts([])
