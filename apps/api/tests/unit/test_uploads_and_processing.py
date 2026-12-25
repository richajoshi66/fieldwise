"""Preparing uploaded pages, reading them end to end, and the OCR port."""

import io

import pytest
from PIL import Image

from fieldwise.ai.port import RateLimitedError
from fieldwise.pipeline.confidence import load_confidence_model
from fieldwise.pipeline.document_types import DOCUMENT_TYPES, scoring_for
from fieldwise.pipeline.ocr import NoOcr, lines_from_result, make_ocr_engine
from fieldwise.pipeline.process import read_document
from fieldwise.pipeline.upload import MAX_SIDE, UnsupportedImageError, prepare_page
from tests.fakes import INVOICE, RECEIPT, ScriptedModel, gateway, page, reply


def _size(jpeg: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(jpeg)) as image:
        assert image.format == "JPEG"
        return image.size


class TestPreparePage:
    def test_large_pages_are_scaled_so_the_long_side_matches_the_evaluation_images(self) -> None:
        prepared = prepare_page(page(2000, 3200))
        assert max(prepared.width, prepared.height) == MAX_SIDE
        assert _size(prepared.jpeg) == (prepared.width, prepared.height) == (1000, 1600)

    def test_small_pages_keep_their_size_and_become_jpeg(self) -> None:
        prepared = prepare_page(page(300, 500, "WEBP"))
        assert _size(prepared.jpeg) == (300, 500)

    def test_camera_photos_are_turned_upright_from_their_exif_orientation(self) -> None:
        image = Image.new("RGB", (600, 400))
        exif = image.getexif()
        exif[0x0112] = 6  # rotated 90 degrees clockwise
        out = io.BytesIO()
        image.save(out, format="JPEG", exif=exif)
        prepared = prepare_page(out.getvalue())
        assert (prepared.width, prepared.height) == (400, 600)

    @pytest.mark.parametrize("image_format", ["GIF", "TIFF", "BMP"])
    def test_formats_other_than_jpeg_png_and_webp_are_never_decoded(
        self, image_format: str
    ) -> None:
        with pytest.raises(UnsupportedImageError, match="JPEG, PNG or WebP"):
            prepare_page(page(image_format=image_format))

    def test_bytes_that_are_not_an_image_are_refused(self) -> None:
        with pytest.raises(UnsupportedImageError, match="JPEG, PNG or WebP"):
            prepare_page(b"%PDF-1.7 not an image")

    def test_images_that_would_decode_to_too_many_pixels_are_refused(self) -> None:
        with pytest.raises(UnsupportedImageError, match="too large"):
            prepare_page(page(8000, 6000))


class TestOcr:
    async def test_without_an_engine_no_lines_are_read(self) -> None:
        engine = make_ocr_engine("none")
        assert isinstance(engine, NoOcr)
        assert await engine.read(b"") == []

    def test_the_rapidocr_engine_is_chosen_by_name(self) -> None:
        assert make_ocr_engine("rapidocr").name == "rapidocr"

    def test_pixel_boxes_become_page_relative_lines(self) -> None:
        lines = lines_from_result(
            [[(10, 20), (110, 20), (110, 40), (10, 40)]], ["TOTAL 30.000"], [0.97], 200, 400
        )
        assert lines[0].text == "TOTAL 30.000"
        assert (lines[0].box.x0, lines[0].box.y0, lines[0].box.x1, lines[0].box.y1) == (
            0.05,
            0.05,
            0.55,
            0.1,
        )


class TestDocumentTypes:
    def test_every_type_with_a_fitted_model_can_be_scored(self) -> None:
        for name in DOCUMENT_TYPES:
            scoring = scoring_for(name)
            assert scoring is not None
            assert scoring.curve.threshold_for(0.98) is not None

    def test_a_type_without_a_fitted_model_cannot_be_scored(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def missing(version: str) -> None:
            raise FileNotFoundError(version)

        monkeypatch.setattr("fieldwise.pipeline.document_types.load_confidence_model", missing)
        assert scoring_for("receipt") is None


class TestReadDocument:
    async def test_a_receipt_is_read_twice_and_every_field_gets_a_confidence(self) -> None:
        model = ScriptedModel(reply(RECEIPT))
        reading = await read_document(
            gateway(model),
            NoOcr(),
            "receipt",
            page(),
            load_confidence_model("receipt_v1-cord-mild"),
        )
        assert sorted(model.calls) == ["extract.fast", "extract.fast.sample"]
        assert [f.name for f in reading.assessment.fields] == list(DOCUMENT_TYPES["receipt"].fields)
        assert all(0 < c < 1 for c in reading.confidences.values())
        assert reading.items == RECEIPT["items"]
        assert reading.model == "extract.fast"

    async def test_disagreeing_readings_lower_the_confidence_of_that_field(self) -> None:
        model = ScriptedModel(
            lambda name: reply(
                RECEIPT, total_price="31.000" if name.endswith("sample") else "30.000"
            )
        )
        confidence_model = load_confidence_model("receipt_v1-cord-mild")
        agree = await read_document(
            gateway(ScriptedModel(reply(RECEIPT))), NoOcr(), "receipt", page(), confidence_model
        )
        differ = await read_document(gateway(model), NoOcr(), "receipt", page(), confidence_model)
        assert differ.confidences["total_price"] < agree.confidences["total_price"]
        assert differ.confidences["cash_price"] == agree.confidences["cash_price"]

    async def test_a_commercial_invoice_is_read_with_its_own_schema(self) -> None:
        reading = await read_document(
            gateway(ScriptedModel(reply(INVOICE))),
            NoOcr(),
            "commercial_invoice",
            page(),
            load_confidence_model("freight_invoice_v1-freight"),
        )
        values = {f.name: f.value for f in reading.assessment.fields}
        assert values["container_number"] == "CSQU3054383"
        assert reading.items[0]["description"] == "Ceramic tiles"

    async def test_model_errors_reach_the_caller_so_the_job_can_retry(self) -> None:
        with pytest.raises(RateLimitedError):
            await read_document(
                gateway(ScriptedModel(RateLimitedError("slow down", 7.0))),
                NoOcr(),
                "receipt",
                page(),
                load_confidence_model("receipt_v1-cord-mild"),
            )
