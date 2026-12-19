import io
from typing import Any

import pytest
from PIL import Image

from evals.cord import TRUTH_PATHS, TruthItem, parse_truth, prepare_image
from fieldwise.pipeline.receipt import AMOUNT_FIELDS


def test_every_extracted_amount_has_a_ground_truth_location() -> None:
    assert set(TRUTH_PATHS) == set(AMOUNT_FIELDS)


def test_truth_with_a_single_menu_item_and_sub_items() -> None:
    gt: dict[str, Any] = {
        "menu": {
            "nm": "JASMINE MT ( L )",
            "cnt": "1",
            "price": "24,000",
            "sub": {"nm": "COCONUT JELLY ( L )", "price": "4,000"},
        },
        "sub_total": {"subtotal_price": "28,000"},
        "total": {"total_price": "28,000", "cashprice": "100,000", "changeprice": "72,000"},
    }

    truth = parse_truth(gt)

    assert truth.items == (TruthItem("JASMINE MT ( L )", "1", "24,000"),)
    assert truth.amounts["subtotal_price"] == ("28,000",)
    assert truth.amounts["cash_price"] == ("100,000",)
    assert truth.amounts["change_price"] == ("72,000",)
    assert truth.amounts["tax_price"] == ()


def test_truth_with_a_list_of_items_some_without_quantity() -> None:
    gt = {"menu": [{"nm": "A", "price": "17500"}, {"nm": "B", "cnt": "2", "price": "46000"}]}

    truth = parse_truth(gt)

    assert truth.items == (TruthItem("A", None, "17500"), TruthItem("B", "2", "46000"))
    assert all(values == () for values in truth.amounts.values())


def test_a_field_printed_twice_keeps_both_values() -> None:
    truth = parse_truth({"sub_total": {"tax_price": ["1.000", "2.000"]}})

    assert truth.amounts["tax_price"] == ("1.000", "2.000")


@pytest.mark.parametrize("section", [None, "text", ["a", "b"]])
def test_a_section_that_is_not_a_mapping_has_no_values(section: object) -> None:
    truth = parse_truth({"total": section, "menu": []})

    assert truth.amounts["total_price"] == ()
    assert truth.items == ()


def test_prepared_images_are_jpeg_with_the_long_side_capped() -> None:
    buffer = io.BytesIO()
    Image.new("RGBA", (1000, 3200), (255, 255, 255, 255)).save(buffer, format="PNG")

    prepared = prepare_image(buffer.getvalue())

    with Image.open(io.BytesIO(prepared)) as image:
        assert image.format == "JPEG"
        assert image.size == (500, 1600)


def test_small_images_are_not_enlarged() -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (400, 600)).save(buffer, format="PNG")

    with Image.open(io.BytesIO(prepare_image(buffer.getvalue()))) as image:
        assert image.size == (400, 600)
