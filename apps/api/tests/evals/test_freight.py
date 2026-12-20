import io
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from evals import report
from evals.cassette import CassetteModel
from evals.freight import dataset, generate, render
from evals.freight.calibrate import field_records
from evals.freight.run import (
    EMPTY,
    InvoiceRun,
    build_result,
    evaluate,
    field_outcome,
    score_invoice,
)
from evals.ocr import lines_to_json
from evals.run import EVALS_DIR, Pacer
from fieldwise.ai.catalog import ModelCatalog
from fieldwise.ai.gateway import ModelGateway
from fieldwise.pipeline.freight import FREIGHT_FIELDS, FreightInvoiceExtraction
from fieldwise.pipeline.page import Box, OcrLine
from fieldwise.pipeline.validators.checkdigits import is_valid_container_number
from fieldwise.pipeline.validators.freight import SELLER_PAYS_CARRIAGE, SELLER_PAYS_INSURANCE

CATALOG = Path(__file__).resolve().parents[2] / "config" / "models.toml"
INVOICES = [generate.generate(seed, f"doc-{seed}") for seed in range(60)]


def test_the_same_seed_always_draws_the_same_invoice() -> None:
    assert generate.generate(7, "a") == generate.generate(7, "a")
    assert generate.generate(7, "a") != generate.generate(8, "a")


@pytest.mark.parametrize("invoice", INVOICES, ids=lambda i: i.id)
def test_every_invoice_obeys_the_conventions_the_validators_check(
    invoice: generate.Invoice,
) -> None:
    assert sum(i.amount for i in invoice.items) == invoice.subtotal
    assert all(i.quantity * i.unit_price == i.amount for i in invoice.items)
    charges = (invoice.freight_charge or 0) + (invoice.insurance or 0)
    assert invoice.total_amount == invoice.subtotal + charges
    assert (invoice.freight_charge is not None) == (invoice.incoterm in SELLER_PAYS_CARRIAGE)
    assert (invoice.insurance is not None) == (invoice.incoterm in SELLER_PAYS_INSURANCE)
    assert is_valid_container_number(invoice.container_number)
    assert invoice.gross_weight_kg > invoice.net_weight_kg
    assert invoice.port_of_loading.country != invoice.port_of_discharge.country


def test_the_pack_covers_every_layout_scan_strength_and_number_style() -> None:
    assert {i.layout for i in INVOICES} == {"classic", "banded", "compact"}
    assert {i.noise for i in INVOICES} == {"light", "medium", "heavy"}
    assert {i.number_style for i in INVOICES} == {"en", "eu"}
    assert any(i.freight_charge is None for i in INVOICES)


def test_amounts_and_dates_print_in_each_convention() -> None:
    assert generate.format_amount(Decimal("12345.6"), "en") == "12,345.60"
    assert generate.format_amount(Decimal("12345.6"), "eu") == "12.345,60"
    assert generate.format_amount(Decimal(4086), "eu", whole=True) == "4.086"
    day = date(2025, 7, 5)
    assert [generate.format_date(day, s) for s in ("dotted", "day_mon_dash", "month_name_day")] == [
        "05.07.2025",
        "05-Jul-2025",
        "July 5, 2025",
    ]
    assert generate.format_container("CSQU3054383", True) == "CSQU 305438 3"


def test_the_page_prints_each_field_beside_its_look_alike() -> None:
    invoice = next(i for i in INVOICES if i.layout == "classic" and i.freight_charge is None)

    printed = render.printed(invoice)

    values = dict(printed.meta)
    assert values["B/L No."] == invoice.bill_of_lading_number
    assert values["Booking No."] == invoice.booking_number
    assert values["Seal No."] == invoice.seal_number
    assert ("Ocean Freight", "collect") in printed.charges
    assert any(label == "Net Weight" for label, _ in printed.weights)


def test_truth_lists_every_acceptable_reading() -> None:
    invoice = INVOICES[0]

    truth = generate.truth(invoice)

    assert set(truth) == set(FREIGHT_FIELDS)
    assert invoice.port_of_loading.name in truth["port_of_loading"]
    assert truth["invoice_date"] == [invoice.invoice_date.isoformat()]


@pytest.mark.parametrize("noise", ["light", "heavy"])
def test_a_scan_is_a_smaller_greyscale_jpeg(noise: str) -> None:
    invoice = INVOICES[0]
    page = render.render_page(invoice)

    scanned = render.scan(page, noise, seed=1)  # type: ignore[arg-type]

    with Image.open(io.BytesIO(scanned)) as image:
        assert image.format == "JPEG"
        assert image.mode == "L"
        assert image.width == round(render.WIDTH * render.SCANS[noise].scale)  # type: ignore[index]


def test_every_layout_renders() -> None:
    for layout in ("classic", "banded", "compact"):
        invoice = next(i for i in INVOICES if i.layout == layout)
        assert render.render_page(invoice).size == (render.WIDTH, render.HEIGHT)


def test_the_committed_pack_matches_its_manifest() -> None:
    samples = list(dataset.load("validation", limit=3))

    assert [s.id for s in samples] == [dataset.document_id("validation", i) for i in range(3)]
    assert samples[0].truth["invoice_number"]


def test_a_changed_image_is_refused(tmp_path: Path) -> None:
    images, manifests = tmp_path / "images", tmp_path / "manifest"
    original = dataset.DOCUMENTS
    try:
        dataset.DOCUMENTS = 1
        dataset.write_manifest(["test"], images_dir=images, manifest_dir=manifests)
        assert len(list(dataset.load("test", images_dir=images, manifest_dir=manifests))) == 1
        image = images / f"{dataset.document_id('test', 0)}.jpg"
        image.write_bytes(image.read_bytes() + b"\0")
        with pytest.raises(dataset.ImageMismatchError, match="rebuilt image differs"):
            list(dataset.load("test", images_dir=images, manifest_dir=manifests))
        image.unlink()  # a missing image is rendered again and matches
        assert len(list(dataset.load("test", images_dir=images, manifest_dir=manifests))) == 1
    finally:
        dataset.DOCUMENTS = original


def extraction(**fields: Any) -> FreightInvoiceExtraction:
    data: dict[str, Any] = dict.fromkeys(FREIGHT_FIELDS)
    data["items"] = fields.pop("items", [])
    data.update(fields)
    return FreightInvoiceExtraction.model_validate(data)


def sample(truth: dict[str, tuple[str, ...]]) -> dataset.FreightSample:
    full = {name: truth.get(name, ()) for name in FREIGHT_FIELDS}
    return dataset.FreightSample("d1", b"", full, ("1,000.00",), "classic", "heavy")


def test_fields_are_scored_by_kind() -> None:
    assert field_outcome("port_of_loading", ["Santos", "Santos, Brazil"], "SANTOS") == "correct"
    assert field_outcome("invoice_date", ["2025-07-05"], "05.07.2025") == "correct"
    assert field_outcome("invoice_date", ["2025-07-05"], "07/05/2025") == "missed"
    assert field_outcome("container_number", ["CSQU3054383"], "CSQU3054388") == "wrong"
    assert field_outcome("freight_charge", [], "collect") == "correctly_absent"
    assert field_outcome("freight_charge", [], "120.00") == "invented"


def test_an_invoice_score_counts_items_by_amount() -> None:
    found = extraction(
        invoice_number="INV-1",
        items=[{"description": "x", "quantity": "1", "unit_price": None, "amount": "1.000,00"}],
    )

    score = score_invoice(sample({"invoice_number": ("INV-1",)}), found)

    assert score.all_fields_right
    assert (score.item_matches, score.items_predicted, score.items_true) == (1, 1, 1)


def runs() -> list[InvoiceRun]:
    s = sample({"invoice_number": ("INV-1",), "total_amount": ("1,000.00",)})
    good = extraction(invoice_number="INV-1", total_amount="1,000.00")
    return [
        InvoiceRun(s, score_invoice(s, good), good, None, 1500.0, 10, 5, "m"),
        InvoiceRun(s, score_invoice(s, EMPTY), EMPTY, "boom", None, 0, 0, None),
    ]


def test_results_and_report_cover_the_freight_pack(tmp_path: Path) -> None:
    result = build_result(runs(), model="extract.fast", spec_model="m", split="test")

    assert result["aggregate"]["failed_documents"] == 1
    assert result["by_noise"]["heavy"]["documents"] == 2
    assert result["fields"]["total_amount"]["missed"] == 1
    out = tmp_path / "results" / "freight-test"
    out.mkdir(parents=True)
    (out / "extract.fast.json").write_text(json.dumps(result), encoding="utf-8")

    report.write_all(tmp_path / "results")

    text = (tmp_path / "RESULTS.md").read_text(encoding="utf-8")
    assert "## Extraction: synthetic freight invoices" in text
    assert "| heavy | 2 |" in text
    summary = (tmp_path / "results" / "summary.json").read_text("utf-8")
    assert "documents_all_fields_right" in summary


def test_freight_field_records_use_the_invoice_signals(tmp_path: Path) -> None:
    lines = [OcrLine("Container No. CSQU 305438 3", 0.9, Box(0, 0, 1, 1))]
    (tmp_path / "d1.json").write_text(lines_to_json(lines, "test"), encoding="utf-8")
    s = sample({"container_number": ("CSQU3054383",)})
    found = extraction(container_number="CSQU3054383")
    other = extraction(container_number="CSQU3054388")
    answer = InvoiceRun(s, score_invoice(s, found), found, None, 1.0, 1, 1, "m")
    second = InvoiceRun(s, score_invoice(s, other), other, None, 1.0, 1, 1, "m")

    records = {r.field: r for r in field_records([answer], [second], tmp_path)}

    container = records["container_number"].evidence
    assert (container.present, container.agrees, container.grounded) == (True, False, True)
    assert container.validator == "pass"
    assert container.page_readable  # the serial number counts as a number read
    elsewhere = dataset.FreightSample("d2", b"", s.truth, (), "classic", "light")
    moved = InvoiceRun(elsewhere, answer.score, found, None, 1.0, 1, 1, "m")
    with pytest.raises(ValueError, match="aligned"):
        field_records([answer], [moved], tmp_path)


async def test_recorded_freight_replies_replay_exactly() -> None:
    catalog = ModelCatalog.from_file(CATALOG)
    cassette = CassetteModel(EVALS_DIR / "cassettes" / "freight-validation", "replay")
    gateway = ModelGateway(catalog, {"gemini": cassette})
    samples = list(dataset.load("validation", limit=2))

    replayed = await evaluate(samples, gateway, "extract.fast", 2, Pacer(0))

    assert [r.error for r in replayed] == [None, None]
    assert all(r.score.fields["invoice_number"] == "correct" for r in replayed)
