"""The receipt extraction schema.

Values are transcribed as printed (``"60.000"``, ``"Rp 24,000"``) and normalised
in code afterwards. Asking the model to convert formats itself mixes two jobs and
hides which one failed.
"""

from pydantic import BaseModel, ConfigDict, Field

AMOUNT_FIELDS: tuple[str, ...] = (
    "subtotal_price",
    "discount_price",
    "service_price",
    "tax_price",
    "total_price",
    "cash_price",
    "change_price",
    "credit_card_price",
)

_AS_PRINTED = "Copy the amount exactly as printed, including separators. Null if not printed."


class LineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="The item name exactly as printed.")
    quantity: str | None = Field(description="The quantity as printed, or null if not printed.")
    price: str | None = Field(
        description="The total price for this line as printed (not the unit price), or null."
    )


class ReceiptExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[LineItem] = Field(
        description=(
            "Every purchased item line, top to bottom. Add-ons or modifiers printed "
            "under an item belong to that item and are not listed separately."
        )
    )
    subtotal_price: str | None = Field(description=f"Subtotal before tax. {_AS_PRINTED}")
    discount_price: str | None = Field(description=f"Total discount. {_AS_PRINTED}")
    service_price: str | None = Field(description=f"Service charge. {_AS_PRINTED}")
    tax_price: str | None = Field(description=f"Tax amount. {_AS_PRINTED}")
    total_price: str | None = Field(description=f"Grand total to pay. {_AS_PRINTED}")
    cash_price: str | None = Field(description=f"Cash tendered by the customer. {_AS_PRINTED}")
    change_price: str | None = Field(description=f"Change returned. {_AS_PRINTED}")
    credit_card_price: str | None = Field(description=f"Amount paid by card. {_AS_PRINTED}")


LABELS: dict[str, str] = {
    "subtotal_price": "Subtotal",
    "discount_price": "Discount",
    "service_price": "Service charge",
    "tax_price": "Tax",
    "total_price": "Total",
    "cash_price": "Cash tendered",
    "change_price": "Change",
    "credit_card_price": "Card payment",
}
