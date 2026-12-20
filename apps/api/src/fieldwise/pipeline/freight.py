"""The commercial-invoice extraction schema for ocean freight.

Every value is transcribed as printed and normalised in code by its kind, as for
receipts. The schema is written for this project from public conventions
(Incoterms 2020, ISO 6346, ISO 4217); it is not taken from any real system.
"""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from fieldwise.pipeline.normalize import (
    normalize_amount,
    normalize_code,
    normalize_date,
    normalize_text,
)

FieldKind = Literal["amount", "id", "code", "date", "text", "incoterm"]

FREIGHT_FIELDS: Mapping[str, FieldKind] = {
    "invoice_number": "id",
    "invoice_date": "date",
    "bill_of_lading_number": "id",
    "container_number": "id",
    "port_of_loading": "text",
    "port_of_discharge": "text",
    "incoterm": "incoterm",
    "currency": "code",
    "subtotal": "amount",
    "freight_charge": "amount",
    "insurance": "amount",
    "total_amount": "amount",
    "gross_weight_kg": "amount",
}

INCOTERMS = frozenset({"EXW", "FCA", "FAS", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DDP"})

_AS_PRINTED = "Copy it exactly as printed. Null if not printed."


def normalize_incoterm(text: str | None) -> str | None:
    """The Incoterms rule in a printed term such as ``CIF Rotterdam``, or ``None``."""
    if text is None:
        return None
    for word in (normalize_code(w) for w in text.split()):
        if word in INCOTERMS:
            return word
    return None


def normalize_field(kind: FieldKind, text: str | None) -> Decimal | str | date | None:
    """A printed value in the form it is compared in, or ``None`` if it has none."""
    if kind == "amount":
        return normalize_amount(text)
    if kind == "date":
        return normalize_date(text)
    if kind == "text":
        return normalize_text(text)
    if kind == "incoterm":
        return normalize_incoterm(text)
    return normalize_code(text)


class FreightLineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(description="The goods description exactly as printed.")
    quantity: str | None = Field(description="The quantity as printed, without its unit, or null.")
    unit_price: str | None = Field(description="The price per unit as printed, or null.")
    amount: str | None = Field(description="The line total as printed, or null.")


class FreightInvoiceExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[FreightLineItem] = Field(
        description="Every goods line in the table, top to bottom."
    )
    invoice_number: str | None = Field(description=f"The invoice number. {_AS_PRINTED}")
    invoice_date: str | None = Field(description=f"The date of the invoice. {_AS_PRINTED}")
    bill_of_lading_number: str | None = Field(
        description=f"The bill of lading (B/L) number, not a booking number. {_AS_PRINTED}"
    )
    container_number: str | None = Field(
        description=f"The shipping container number, not a seal number. {_AS_PRINTED}"
    )
    port_of_loading: str | None = Field(description=f"The port of loading. {_AS_PRINTED}")
    port_of_discharge: str | None = Field(description=f"The port of discharge. {_AS_PRINTED}")
    incoterm: str | None = Field(
        description=f"The Incoterms delivery term, such as FOB or CIF. {_AS_PRINTED}"
    )
    currency: str | None = Field(description=f"The invoice currency code. {_AS_PRINTED}")
    subtotal: str | None = Field(
        description=f"The total of the goods lines, before freight and insurance. {_AS_PRINTED}"
    )
    freight_charge: str | None = Field(
        description=f"The freight amount charged on this invoice. {_AS_PRINTED}"
    )
    insurance: str | None = Field(
        description=f"The insurance amount charged on this invoice. {_AS_PRINTED}"
    )
    total_amount: str | None = Field(description=f"The invoice total to be paid. {_AS_PRINTED}")
    gross_weight_kg: str | None = Field(
        description=f"The gross weight in kilograms, not the net weight. {_AS_PRINTED}"
    )


LABELS: dict[str, str] = {
    "invoice_number": "Invoice number",
    "invoice_date": "Invoice date",
    "bill_of_lading_number": "Bill of lading",
    "container_number": "Container",
    "port_of_loading": "Port of loading",
    "port_of_discharge": "Port of discharge",
    "incoterm": "Incoterm",
    "currency": "Currency",
    "subtotal": "Subtotal",
    "freight_charge": "Freight",
    "insurance": "Insurance",
    "total_amount": "Total",
    "gross_weight_kg": "Gross weight (kg)",
}
