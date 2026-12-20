"""Print an invoice onto an A4 page and scan it. Deterministic for a given Pillow build.

Three layouts word and place the same fields differently, so the model cannot
rely on one template. The "scan" then rotates the page slightly, adds speckle,
lowers the resolution, blurs and compresses it, at one of three strengths.

The font is the one Pillow bundles, so rendering needs no system fonts. Pillow
is pinned in ``uv.lock``; ``evals.freight.dataset`` records each image's hash
and refuses to evaluate on bytes that differ from the recorded run.
"""

import functools
import io
import random
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from evals.freight.generate import (
    Invoice,
    Noise,
    format_amount,
    format_container,
    format_date,
    format_port,
)
from fieldwise.pipeline.validators.freight import SELLER_PAYS_CARRIAGE

WIDTH, HEIGHT = 1240, 1754  # A4 at 150 dpi
MARGIN = 80
INK = 20


@dataclass(frozen=True)
class Scan:
    max_angle: float  # degrees, either way
    scale: float
    blur_radius: float
    jpeg_quality: int
    speckle: float  # share of pixels turned dark


SCANS: dict[Noise, Scan] = {
    "light": Scan(max_angle=0.4, scale=0.8, blur_radius=0.3, jpeg_quality=70, speckle=0.0),
    "medium": Scan(max_angle=0.9, scale=0.62, blur_radius=0.6, jpeg_quality=45, speckle=0.001),
    "heavy": Scan(max_angle=1.4, scale=0.5, blur_radius=0.85, jpeg_quality=30, speckle=0.003),
}

LABELS = {
    "classic": {
        "invoice_number": "Invoice No.", "invoice_date": "Invoice Date",
        "order_reference": "Our Order Ref.", "bill_of_lading_number": "B/L No.",
        "booking_number": "Booking No.", "container_number": "Container No.",
        "seal_number": "Seal No.", "port_of_loading": "Port of Loading",
        "port_of_discharge": "Port of Discharge", "incoterm": "Incoterms 2020",
        "currency": "Currency", "subtotal": "Subtotal", "freight": "Ocean Freight",
        "insurance": "Insurance", "total": "Invoice Total", "gross": "Gross Weight",
        "net": "Net Weight", "packages": "Packages",
    },
    "banded": {
        "invoice_number": "INVOICE #", "invoice_date": "DATE", "order_reference": "SALES ORDER",
        "bill_of_lading_number": "BILL OF LADING", "booking_number": "BOOKING REF",
        "container_number": "CONTAINER", "seal_number": "SEAL", "port_of_loading": "POL",
        "port_of_discharge": "POD", "incoterm": "TERMS OF DELIVERY", "currency": "CURRENCY",
        "subtotal": "GOODS VALUE", "freight": "FREIGHT", "insurance": "INSURANCE",
        "total": "TOTAL DUE", "gross": "GROSS WT", "net": "NET WT", "packages": "PACKAGES",
    },
    "compact": {
        "invoice_number": "Inv. no:", "invoice_date": "Issued:", "order_reference": "S/O:",
        "bill_of_lading_number": "B/L:", "booking_number": "Bkg:", "container_number": "Cntr:",
        "seal_number": "Seal:", "port_of_loading": "From:", "port_of_discharge": "To:",
        "incoterm": "Delivery:", "currency": "Ccy:", "subtotal": "Sub-total",
        "freight": "Freight", "insurance": "Insurance", "total": "Total",
        "gross": "G.W.", "net": "N.W.", "packages": "Pkgs",
    },
}  # fmt: skip


@functools.cache
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


class Page:
    def __init__(self) -> None:
        self.image = Image.new("L", (WIDTH, HEIGHT), 255)
        self.draw = ImageDraw.Draw(self.image)

    def text(
        self, x: float, y: float, s: str, size: int = 21, *, bold: bool = False, anchor: str = "la"
    ) -> None:
        self.draw.text(
            (x, y), s, fill=INK, font=_font(size), anchor=anchor, stroke_width=1 if bold else 0,
            stroke_fill=INK,
        )  # fmt: skip

    def rule(self, x0: float, x1: float, y: float, width: int = 1) -> None:
        self.draw.line([(x0, y), (x1, y)], fill=INK, width=width)

    def box(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.draw.rectangle([(x0, y0), (x1, y1)], outline=INK, width=1)


@dataclass(frozen=True)
class Printed:
    """The invoice's values as they appear on the page."""

    meta: list[tuple[str, str]]
    charges: list[tuple[str, str]]
    total: tuple[str, str]
    weights: list[tuple[str, str]]


def printed(invoice: Invoice) -> Printed:
    labels = LABELS[invoice.layout]
    style = invoice.number_style
    whole = invoice.currency == "JPY"

    def money(value: Decimal) -> str:
        return format_amount(value, style, whole=whole)

    seller_pays = invoice.incoterm in SELLER_PAYS_CARRIAGE
    place = invoice.port_of_discharge if seller_pays else invoice.port_of_loading
    meta = [
        (labels["invoice_number"], invoice.invoice_number),
        (labels["invoice_date"], format_date(invoice.invoice_date, invoice.date_style)),
        (labels["order_reference"], invoice.order_reference),
        (labels["bill_of_lading_number"], invoice.bill_of_lading_number),
        (labels["booking_number"], invoice.booking_number),
        (
            labels["container_number"],
            format_container(invoice.container_number, invoice.layout == "banded"),
        ),
        (labels["seal_number"], invoice.seal_number),
        (labels["port_of_loading"], format_port(invoice.port_of_loading, invoice.port_shows_code)),
        (
            labels["port_of_discharge"],
            format_port(invoice.port_of_discharge, invoice.port_shows_code),
        ),
        (labels["incoterm"], f"{invoice.incoterm} {place.name}"),
        (labels["currency"], invoice.currency),
    ]
    charges = [(labels["subtotal"], money(invoice.subtotal))]
    if invoice.freight_charge is not None:
        charges.append((labels["freight"], money(invoice.freight_charge)))
    elif invoice.layout != "compact":
        charges.append((labels["freight"], "collect"))
    if invoice.insurance is not None:
        charges.append((labels["insurance"], money(invoice.insurance)))
    elif invoice.layout == "classic":
        charges.append((labels["insurance"], "by buyer"))
    unit = "kg" if invoice.layout != "banded" else "KG"
    weights = [
        (labels["packages"], f"{invoice.packages} cartons"),
        (
            labels["net"],
            f"{format_amount(Decimal(invoice.net_weight_kg), style, whole=True)} {unit}",
        ),
        (
            labels["gross"],
            f"{format_amount(Decimal(invoice.gross_weight_kg), style, whole=True)} {unit}",
        ),
    ]
    total = (f"{labels['total']} {invoice.currency}", money(invoice.total_amount))
    return Printed(meta, charges, total, weights)


def _parties(page: Page, invoice: Invoice, y: float) -> float:
    s, b = invoice.seller, invoice.buyer
    page.text(MARGIN, y, "Seller / Exporter", 17)
    page.text(WIDTH / 2 + 20, y, "Buyer / Consignee", 17)
    for i, line in enumerate((s.name, s.street, f"{s.city}, {s.country}")):
        page.text(MARGIN, y + 26 + i * 28, line, 21, bold=i == 0)
    for i, line in enumerate((b.name, b.street, f"{b.city}, {b.country}")):
        page.text(WIDTH / 2 + 20, y + 26 + i * 28, line, 21, bold=i == 0)
    return y + 26 + 3 * 28 + 24


def _items(page: Page, invoice: Invoice, y: float) -> float:
    style, whole = invoice.number_style, invoice.currency == "JPY"
    columns = (MARGIN, MARGIN + 50, 570, 690, 780, 870, WIDTH - MARGIN)
    heads = ("No.", "Description of goods", "HS code", "Qty", "Unit", "Unit price", "Amount")
    page.rule(MARGIN, WIDTH - MARGIN, y, 2)
    for x, head in zip(columns[:5], heads[:5], strict=True):
        page.text(x, y + 10, head, 18, bold=True)
    page.text(columns[5] + 110, y + 10, heads[5], 18, bold=True, anchor="ra")
    page.text(columns[6], y + 10, heads[6], 18, bold=True, anchor="ra")
    y += 42
    page.rule(MARGIN, WIDTH - MARGIN, y)
    for n, item in enumerate(invoice.items, start=1):
        y += 12
        page.text(columns[0], y, str(n), 20)
        page.text(columns[1], y, item.description, 20)
        page.text(columns[2], y, item.hs_code, 20)
        page.text(columns[3], y, str(item.quantity), 20)
        page.text(columns[4], y, item.unit, 20)
        page.text(
            columns[5] + 110, y, format_amount(item.unit_price, style, whole=whole), 20, anchor="ra"
        )
        page.text(columns[6], y, format_amount(item.amount, style, whole=whole), 20, anchor="ra")
        y += 30
    page.rule(MARGIN, WIDTH - MARGIN, y + 8, 2)
    return y + 30


def _amount_rows(
    page: Page, rows: Sequence[tuple[str, str]], total: tuple[str, str], y: float, x_label: float
) -> float:
    for label, value in rows:
        page.text(x_label, y, label, 21)
        page.text(WIDTH - MARGIN, y, value, 21, anchor="ra")
        y += 32
    page.rule(x_label, WIDTH - MARGIN, y)
    page.text(x_label, y + 10, total[0], 23, bold=True)
    page.text(WIDTH - MARGIN, y + 10, total[1], 23, bold=True, anchor="ra")
    return y + 60


def _footer(page: Page, invoice: Invoice, y: float) -> None:
    page.text(MARGIN, y, f"Country of origin: {invoice.seller.country}", 19)
    page.text(MARGIN, y + 30, "We certify that this invoice is true and correct.", 19)
    page.rule(WIDTH - MARGIN - 360, WIDTH - MARGIN, y + 110)
    page.text(WIDTH - MARGIN - 360, y + 120, "Authorised signature", 17)


def _classic(page: Page, invoice: Invoice, p: Printed) -> None:
    page.text(WIDTH - MARGIN, MARGIN, "COMMERCIAL INVOICE", 40, bold=True, anchor="ra")
    y = _parties(page, invoice, MARGIN + 80)
    half = (len(p.meta) + 1) // 2
    for i, (label, value) in enumerate(p.meta):
        x = MARGIN if i < half else WIDTH / 2 + 20
        row = y + (i % half) * 32
        page.text(x, row, label, 20)
        page.text(x + 210, row, value, 20)
    y = _items(page, invoice, y + half * 32 + 24)
    y = _amount_rows(page, p.charges, p.total, y, WIDTH / 2 + 60)
    for i, (label, value) in enumerate(p.weights):
        page.text(MARGIN, y + i * 30, f"{label}: {value}", 20)
    _footer(page, invoice, y + 130)


def _banded(page: Page, invoice: Invoice, p: Printed) -> None:
    page.text(MARGIN, MARGIN, "COMMERCIAL INVOICE", 36, bold=True)
    page.rule(MARGIN, WIDTH - MARGIN, MARGIN + 50, 3)
    y = _parties(page, invoice, MARGIN + 70)
    cell_w = (WIDTH - 2 * MARGIN) / 4
    for i, (label, value) in enumerate(p.meta):
        x, row = MARGIN + (i % 4) * cell_w, y + (i // 4) * 70
        page.box(x, row, x + cell_w, row + 70)
        page.text(x + 8, row + 8, label, 15)
        page.text(x + 8, row + 34, value, 20)
    y = _items(page, invoice, y + ((len(p.meta) + 3) // 4) * 70 + 30)
    y = _amount_rows(page, p.charges, p.total, y, WIDTH / 2 + 60)
    band = "   |   ".join(f"{label} {value}" for label, value in p.weights)
    page.text(MARGIN, y, band, 20)
    _footer(page, invoice, y + 60)


def _compact(page: Page, invoice: Invoice, p: Printed) -> None:
    s = invoice.seller
    page.text(MARGIN, MARGIN, s.name, 28, bold=True)
    page.text(MARGIN, MARGIN + 36, f"{s.street}, {s.city}, {s.country}", 19)
    page.text(WIDTH - MARGIN, MARGIN, "Commercial Invoice", 30, bold=True, anchor="ra")
    y: float = MARGIN + 90
    b = invoice.buyer
    page.text(WIDTH / 2 + 60, y, "Sold to:", 18)
    for i, line in enumerate((b.name, b.street, f"{b.city}, {b.country}")):
        page.text(WIDTH / 2 + 60, y + 26 + i * 28, line, 20)
    for i, (label, value) in enumerate(p.meta):
        page.text(MARGIN, y + i * 29, label, 19)
        page.text(MARGIN + 120, y + i * 29, value, 19)
    y = _items(page, invoice, y + len(p.meta) * 29 + 26)
    weights = "   ".join(f"{label} {value}" for label, value in p.weights)
    page.text(MARGIN, y, weights, 19)
    y = _amount_rows(page, p.charges, p.total, y + 50, MARGIN)
    _footer(page, invoice, y + 20)


def render_page(invoice: Invoice) -> Image.Image:
    page = Page()
    {"classic": _classic, "banded": _banded, "compact": _compact}[invoice.layout](
        page, invoice, printed(invoice)
    )
    return page.image


def scan(image: Image.Image, noise: Noise, seed: int) -> bytes:
    settings = SCANS[noise]
    rng = random.Random(seed)  # noqa: S311 - reproducible scan noise, not security
    angle = rng.uniform(-settings.max_angle, settings.max_angle)
    page = image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255)
    if settings.speckle:
        pixels = page.load()
        if pixels is None:
            raise RuntimeError("could not access the page's pixels")
        for _ in range(int(settings.speckle * page.width * page.height)):
            pixels[rng.randrange(page.width), rng.randrange(page.height)] = rng.randint(0, 120)
    size = (round(page.width * settings.scale), round(page.height * settings.scale))
    page = page.resize(size, Image.Resampling.BILINEAR)
    if settings.blur_radius:
        page = page.filter(ImageFilter.GaussianBlur(settings.blur_radius))
    out = io.BytesIO()
    page.save(out, format="JPEG", quality=settings.jpeg_quality)
    return out.getvalue()


def render(invoice: Invoice, seed: int) -> bytes:
    return scan(render_page(invoice), invoice.noise, seed)
