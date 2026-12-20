"""Draw a commercial invoice from a seed. Pure: the same seed gives the same invoice.

Everything is invented. Company names are combinations of common words, street
addresses are made up, container owner codes are random letters. Ports, HS codes,
Incoterms and currencies are public reference data.

The invoice follows the conventions the validators check, because a real
invoice usually does: the lines add up, the total is the subtotal plus the
charges, and freight and insurance appear exactly when the delivery term puts
them on the seller (see ``fieldwise.pipeline.validators.freight``).

Each invoice also prints the look-alike references real ones carry: a booking
number beside the bill of lading number, a seal number beside the container,
net weight beside gross weight, and a sales-order reference beside the invoice
number. Telling them apart is part of the task.
"""

import random
import string
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from fieldwise.pipeline.validators.checkdigits import iso6346_check_digit
from fieldwise.pipeline.validators.freight import SELLER_PAYS_CARRIAGE, SELLER_PAYS_INSURANCE

Layout = Literal["classic", "banded", "compact"]
NumberStyle = Literal["en", "eu"]
DateStyle = Literal["iso", "day_month_name", "dotted", "month_name_day", "day_mon_dash"]
Noise = Literal["light", "medium", "heavy"]
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Port:
    name: str
    country: str
    locode: str


@dataclass(frozen=True)
class Party:
    name: str
    street: str
    city: str
    country: str


@dataclass(frozen=True)
class Item:
    description: str
    hs_code: str
    quantity: int
    unit: str
    unit_price: Decimal
    amount: Decimal


@dataclass(frozen=True)
class Invoice:
    id: str
    layout: Layout
    number_style: NumberStyle
    date_style: DateStyle
    noise: Noise
    seller: Party
    buyer: Party
    invoice_number: str
    order_reference: str
    invoice_date: date
    bill_of_lading_number: str
    booking_number: str
    container_number: str
    seal_number: str
    port_of_loading: Port
    port_of_discharge: Port
    incoterm: str
    currency: str
    items: tuple[Item, ...]
    subtotal: Decimal
    freight_charge: Decimal | None
    insurance: Decimal | None
    total_amount: Decimal
    gross_weight_kg: int
    net_weight_kg: int
    packages: int
    port_shows_code: bool


PORTS = (
    Port("Rotterdam", "Netherlands", "NLRTM"),
    Port("Hamburg", "Germany", "DEHAM"),
    Port("Antwerp", "Belgium", "BEANR"),
    Port("Felixstowe", "United Kingdom", "GBFXT"),
    Port("Valencia", "Spain", "ESVLC"),
    Port("Genoa", "Italy", "ITGOA"),
    Port("Piraeus", "Greece", "GRPIR"),
    Port("Singapore", "Singapore", "SGSIN"),
    Port("Port Klang", "Malaysia", "MYPKG"),
    Port("Nhava Sheva", "India", "INNSA"),
    Port("Chennai", "India", "INMAA"),
    Port("Shanghai", "China", "CNSHA"),
    Port("Ningbo", "China", "CNNGB"),
    Port("Busan", "South Korea", "KRPUS"),
    Port("Yokohama", "Japan", "JPYOK"),
    Port("Melbourne", "Australia", "AUMEL"),
    Port("Sydney", "Australia", "AUSYD"),
    Port("Los Angeles", "United States", "USLAX"),
    Port("Savannah", "United States", "USSAV"),
    Port("Santos", "Brazil", "BRSSZ"),
    Port("Durban", "South Africa", "ZADUR"),
    Port("Jebel Ali", "United Arab Emirates", "AEJEA"),
)
CURRENCY_BY_COUNTRY = {
    "Netherlands": "EUR", "Germany": "EUR", "Belgium": "EUR", "Spain": "EUR", "Italy": "EUR",
    "Greece": "EUR", "United Kingdom": "GBP", "Australia": "AUD", "Japan": "JPY",
}  # fmt: skip
EU_STYLE_COUNTRIES = frozenset(
    {"Netherlands", "Germany", "Belgium", "Spain", "Italy", "Greece", "Brazil"}
)
# Public HS headings with a plausible unit and unit-price range in US dollars.
GOODS = (
    ("Cotton T-shirts, knitted", "6109.10", "pcs", 2, 9),
    ("Ceramic tableware sets", "6912.00", "sets", 8, 40),
    ("LED lamps, E27 base", "8539.52", "pcs", 1, 6),
    ("Stainless steel cutlery", "8215.99", "sets", 4, 25),
    ("Bicycle frames, aluminium", "8714.91", "pcs", 35, 140),
    ("Office chairs, swivel", "9401.31", "pcs", 28, 120),
    ("Green coffee beans, not roasted", "0901.11", "kg", 3, 8),
    ("Olive oil, extra virgin", "1509.20", "l", 4, 11),
    ("Wooden toys", "9503.00", "pcs", 2, 15),
    ("Leather handbags", "4202.21", "pcs", 18, 90),
    ("Solar photovoltaic modules", "8541.43", "pcs", 60, 190),
    ("Printed books", "4901.99", "pcs", 2, 12),
    ("Glass bottles, 750 ml", "7010.90", "pcs", 1, 2),
    ("Hand tools, sets", "8206.00", "sets", 9, 45),
    ("Rubber gaskets", "4016.93", "pcs", 1, 3),
    ("Polyester fabric, woven", "5407.61", "m", 2, 6),
)
_WORDS_A = (
    "Amber", "Cobalt", "Juniper", "Halcyon", "Larkspur", "Meridian", "Saltmarsh", "Tamarind",
    "Kestrel", "Bluewater", "Granite", "Silverbirch", "Copperleaf", "Northgate", "Riverside",
    "Seabright", "Oakhollow", "Westmere", "Brightwell", "Fernhill",
)  # fmt: skip
_WORDS_B = (
    "Trading", "Textiles", "Ceramics", "Components", "Foods", "Instruments", "Supply",
    "Industries", "Imports", "Exports", "Goods", "Manufacturing", "Distribution", "Works",
)  # fmt: skip
_SUFFIX = {
    "Netherlands": "B.V.", "Germany": "GmbH", "Belgium": "NV", "Spain": "S.L.", "Italy": "S.r.l.",
    "Greece": "S.A.", "United Kingdom": "Ltd", "Australia": "Pty Ltd", "United States": "LLC",
    "India": "Pvt. Ltd.", "China": "Co., Ltd.", "Japan": "K.K.", "South Korea": "Co., Ltd.",
    "Singapore": "Pte. Ltd.", "Malaysia": "Sdn. Bhd.", "Brazil": "Ltda.",
    "South Africa": "(Pty) Ltd", "United Arab Emirates": "FZE",
}  # fmt: skip
_STREETS = (
    "Harbour Road", "Quay Street", "Industrial Avenue", "Canal Way", "Dock Lane", "Mill Street",
    "Commerce Park", "Station Road", "Market Square", "Warehouse Row",
)  # fmt: skip
INCOTERMS_USED = ("EXW", "FCA", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP")


def _party(rng: random.Random, port: Port) -> Party:
    name = f"{rng.choice(_WORDS_A)} {rng.choice(_WORDS_B)} {_SUFFIX[port.country]}"
    street = f"{rng.randint(1, 240)} {rng.choice(_STREETS)}"
    return Party(name, street, port.name, port.country)


def container_number(rng: random.Random) -> str:
    owner = "".join(rng.choice(string.ascii_uppercase) for _ in range(3))
    first_ten = f"{owner}U{rng.randint(0, 999_999):06d}"
    return f"{first_ten}{iso6346_check_digit(first_ten)}"


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _items(rng: random.Random, currency: str) -> tuple[Item, ...]:
    scale = Decimal(150) if currency == "JPY" else Decimal(1)
    chosen = rng.sample(GOODS, rng.randint(2, 7))
    items = []
    for description, hs_code, unit, low, high in chosen:
        quantity = rng.choice((50, 80, 100, 120, 150, 200, 240, 300, 400, 500, 600, 1000, 1200))
        unit_price = _money(Decimal(rng.randint(low * 100, high * 100)) / 100 * scale)
        if currency == "JPY":
            unit_price = unit_price.quantize(Decimal(1))
        items.append(Item(description, hs_code, quantity, unit, unit_price, unit_price * quantity))
    return tuple(items)


def generate(seed: int, document_id: str) -> Invoice:
    rng = random.Random(seed)  # noqa: S311 - reproducible synthetic data, not security
    loading, discharge = rng.sample(PORTS, 2)
    while loading.country == discharge.country:
        discharge = rng.choice(PORTS)
    seller, buyer = _party(rng, loading), _party(rng, discharge)
    currency = CURRENCY_BY_COUNTRY.get(loading.country, "USD")
    if rng.random() < 0.3:
        currency = "USD"
    incoterm = rng.choice(INCOTERMS_USED)
    items = _items(rng, currency)
    subtotal = sum((i.amount for i in items), Decimal(0))
    whole = currency == "JPY"

    freight = None
    if incoterm in SELLER_PAYS_CARRIAGE:
        freight = _money(subtotal * Decimal(rng.randint(20, 80)) / 1000)
        freight = freight.quantize(Decimal(1)) if whole else freight
    insurance = None
    if incoterm in SELLER_PAYS_INSURANCE:
        insurance = _money((subtotal + (freight or 0)) * Decimal("1.1") * Decimal("0.004"))
        insurance = insurance.quantize(Decimal(1)) if whole else insurance
    total = subtotal + (freight or 0) + (insurance or 0)

    net = sum(rng.randint(2, 30) * i.quantity // 10 for i in items) + rng.randint(50, 400)
    gross = net + rng.randint(80, 900)
    year = rng.choice((2025, 2026))
    issued = date(year, 1, 1) + timedelta(days=rng.randint(0, 364))
    letters = "".join(rng.choice(string.ascii_uppercase) for _ in range(4))

    return Invoice(
        id=document_id,
        layout=rng.choice(("classic", "banded", "compact")),
        number_style="eu" if loading.country in EU_STYLE_COUNTRIES and currency != "USD" else "en",
        date_style=rng.choice(
            ("iso", "day_month_name", "dotted", "month_name_day", "day_mon_dash")
        ),
        noise=rng.choices(("light", "medium", "heavy"), weights=(3, 4, 3))[0],
        seller=seller,
        buyer=buyer,
        invoice_number=rng.choice(("INV-", "CI-", "", "EX")) + f"{year}{rng.randint(1, 99999):05d}",
        order_reference=f"SO-{rng.randint(10000, 99999)}",
        invoice_date=issued,
        bill_of_lading_number=f"{letters}{rng.randint(10_000_000, 99_999_999)}",
        booking_number=f"BKG{rng.randint(1_000_000, 9_999_999)}",
        container_number=container_number(rng),
        seal_number=f"{rng.choice(('SL', 'ES', 'HS'))}{rng.randint(100_000, 999_999)}",
        port_of_loading=loading,
        port_of_discharge=discharge,
        incoterm=incoterm,
        currency=currency,
        items=items,
        subtotal=subtotal,
        freight_charge=freight,
        insurance=insurance,
        total_amount=total,
        gross_weight_kg=gross,
        net_weight_kg=net,
        packages=rng.randint(4, 60),
        port_shows_code=rng.random() < 0.4,
    )


# --- printing conventions ---------------------------------------------------------------

_MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December",
)  # fmt: skip


def format_amount(value: Decimal, style: NumberStyle, *, whole: bool = False) -> str:
    """``12,345.60`` in English style, ``12.345,60`` in continental European style."""
    text = f"{value:,.0f}" if whole else f"{value:,.2f}"
    if style == "eu":
        text = text.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return text


def format_date(value: date, style: DateStyle) -> str:
    month = _MONTH_NAMES[value.month - 1]
    return {
        "iso": value.isoformat(),
        "day_month_name": f"{value.day} {month} {value.year}",
        "dotted": f"{value.day:02d}.{value.month:02d}.{value.year}",
        "month_name_day": f"{month} {value.day}, {value.year}",
        "day_mon_dash": f"{value.day:02d}-{month[:3]}-{value.year}",
    }[style]


def format_port(port: Port, show_code: bool) -> str:
    return f"{port.name} ({port.locode})" if show_code else f"{port.name}, {port.country}"


def format_container(number: str, spaced: bool) -> str:
    return f"{number[:4]} {number[4:10]} {number[10]}" if spaced else number


def truth(invoice: Invoice) -> dict[str, list[str]]:
    """Every acceptable reading of each field, as text. An empty list: not printed."""
    whole = invoice.currency == "JPY"

    def money(value: Decimal | None) -> list[str]:
        return [] if value is None else [format_amount(value, "en", whole=whole)]

    def port(p: Port) -> list[str]:
        return [p.name, format_port(p, invoice.port_shows_code)]

    return {
        "invoice_number": [invoice.invoice_number],
        "invoice_date": [invoice.invoice_date.isoformat()],
        "bill_of_lading_number": [invoice.bill_of_lading_number],
        "container_number": [invoice.container_number],
        "port_of_loading": port(invoice.port_of_loading),
        "port_of_discharge": port(invoice.port_of_discharge),
        "incoterm": [invoice.incoterm],
        "currency": [invoice.currency],
        "subtotal": money(invoice.subtotal),
        "freight_charge": money(invoice.freight_charge),
        "insurance": money(invoice.insurance),
        "total_amount": money(invoice.total_amount),
        "gross_weight_kg": [str(invoice.gross_weight_kg)],
    }
