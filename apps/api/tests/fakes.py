"""Test doubles shared by unit and database tests: a scripted model, sample replies, pages."""

import io
import json
from collections.abc import Callable
from typing import Any

from PIL import Image

from fieldwise.ai.catalog import ModelCatalog
from fieldwise.ai.gateway import ModelGateway
from fieldwise.ai.port import ModelSpec, StructuredRequest, StructuredResponse, Usage

CATALOG = """
[models."extract.fast"]
provider = "fake"
model = "fake-lite"

[models."extract.fast.sample"]
provider = "fake"
model = "fake-lite"
"""

RECEIPT: dict[str, Any] = {
    "items": [{"name": "Iced tea", "quantity": "2", "price": "30.000"}],
    "subtotal_price": "30.000",
    "discount_price": None,
    "service_price": None,
    "tax_price": None,
    "total_price": "30.000",
    "cash_price": "50.000",
    "change_price": "20.000",
    "credit_card_price": None,
}

INVOICE: dict[str, Any] = {
    "items": [
        {"description": "Ceramic tiles", "quantity": "10", "unit_price": "5.00", "amount": "50.00"}
    ],
    "invoice_number": "INV-1001",
    "invoice_date": "2026-03-04",
    "bill_of_lading_number": "MAEU123456789",
    "container_number": "CSQU3054383",
    "port_of_loading": "Shanghai",
    "port_of_discharge": "Rotterdam",
    "incoterm": "FOB",
    "currency": "USD",
    "subtotal": "50.00",
    "freight_charge": None,
    "insurance": None,
    "total_amount": "50.00",
    "gross_weight_kg": "120",
}

Reply = str | Exception


class ScriptedModel:
    """Answers each call with the next scripted reply: JSON text, or an error to raise.
    A reply can also be a function of the logical model name."""

    def __init__(self, *replies: Reply | Callable[[str], Reply]) -> None:
        self.replies = list(replies)
        self.calls: list[str] = []

    async def generate(
        self,
        spec: ModelSpec,
        request: StructuredRequest,  # noqa: ARG002 - the port
    ) -> StructuredResponse:
        self.calls.append(spec.logical_name)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if callable(reply) and not isinstance(reply, Exception):
            reply = reply(spec.logical_name)
        if isinstance(reply, Exception):
            raise reply
        return StructuredResponse(reply, Usage(100, 20), spec.model, 5.0)


def gateway(model: ScriptedModel) -> ModelGateway:
    return ModelGateway(ModelCatalog.from_toml(CATALOG), {"fake": model})


def reply(data: dict[str, Any], **changes: Any) -> str:
    return json.dumps({**data, **changes})


def page(width: int = 400, height: int = 600, image_format: str = "PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (250, 250, 250)).save(out, format=image_format)
    return out.getvalue()
