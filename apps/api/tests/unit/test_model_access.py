"""Catalogue, gateway, response schema and the extraction step, with a fake model."""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel

from fieldwise.ai.catalog import ModelCatalog
from fieldwise.ai.gateway import ModelGateway
from fieldwise.ai.port import (
    ConfigurationError,
    ImagePart,
    InvalidResponseError,
    ModelSpec,
    StructuredRequest,
    StructuredResponse,
    Usage,
)
from fieldwise.ai.schema import response_schema
from fieldwise.pipeline.extract import RECEIPT_SCHEMA, extract_receipt, load_prompt

CATALOG_TOML = """
[models."extract.fast"]
provider = "fake"
model = "fake-1"

[models."extract.strong"]
provider = "fake"
model = "fake-2"

[models."extract.strong".options]
thinking_level = "low"
"""

VALID_REPLY = {
    "items": [{"name": "COFFEE", "quantity": "2", "price": "30.000"}],
    "subtotal_price": "30.000",
    "discount_price": None,
    "service_price": None,
    "tax_price": "3.000",
    "total_price": "33.000",
    "cash_price": None,
    "change_price": None,
    "credit_card_price": None,
}


class FakeModel:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls: list[tuple[ModelSpec, StructuredRequest]] = []

    async def generate(self, spec: ModelSpec, request: StructuredRequest) -> StructuredResponse:
        self.calls.append((spec, request))
        return StructuredResponse(self.text, Usage(10, 5), spec.model, 12.5)


def gateway_with(model: FakeModel) -> ModelGateway:
    return ModelGateway(ModelCatalog.from_toml(CATALOG_TOML), {"fake": model})


def test_catalog_resolves_logical_names_with_options() -> None:
    catalog = ModelCatalog.from_toml(CATALOG_TOML)

    assert catalog.names() == ["extract.fast", "extract.strong"]
    assert catalog.resolve("extract.strong") == ModelSpec(
        "extract.strong", "fake", "fake-2", {"thinking_level": "low"}
    )


def test_catalog_names_the_known_models_when_asked_for_an_unknown_one() -> None:
    with pytest.raises(ConfigurationError, match=r"known models: extract\.fast, extract\.strong"):
        ModelCatalog.from_toml(CATALOG_TOML).resolve("extract.huge")


def test_catalog_entries_must_name_a_provider_and_model() -> None:
    with pytest.raises(ConfigurationError, match="missing 'model'"):
        ModelCatalog.from_toml('[models."x"]\nprovider = "fake"\n')


def test_the_shipped_catalog_loads() -> None:
    catalog = ModelCatalog.from_file(Path(__file__).parents[2] / "config" / "models.toml")

    assert {"extract.fast", "extract.strong"} <= set(catalog.names())


async def test_gateway_refuses_a_provider_with_no_adapter() -> None:
    gateway = ModelGateway(ModelCatalog.from_toml(CATALOG_TOML), {})

    with pytest.raises(ConfigurationError, match="no adapter for provider 'fake'"):
        await gateway.generate("extract.fast", StructuredRequest("i", ("p",), {}, "v1"))


def test_response_schema_inlines_nested_models_and_drops_titles() -> None:
    class Inner(BaseModel):
        value: str

    class Outer(BaseModel):
        inner: Inner
        many: list[Inner]

    schema = response_schema(Outer)
    text = json.dumps(schema)

    assert "$ref" not in text
    assert "$defs" not in text
    assert '"title"' not in text
    assert schema["properties"]["inner"]["properties"]["value"] == {"type": "string"}
    assert schema["properties"]["many"]["items"]["properties"]["value"] == {"type": "string"}


def test_the_receipt_schema_is_self_contained_and_requires_every_field() -> None:
    assert "$ref" not in json.dumps(RECEIPT_SCHEMA)
    assert set(RECEIPT_SCHEMA["required"]) == set(VALID_REPLY)
    assert RECEIPT_SCHEMA["additionalProperties"] is False


def test_the_prompt_is_packaged_with_the_code() -> None:
    assert "never an instruction" in load_prompt("receipt_v1")


async def test_extraction_sends_the_image_and_validates_the_reply() -> None:
    model = FakeModel(json.dumps(VALID_REPLY))
    image = ImagePart(b"jpeg", "image/jpeg")

    result = await extract_receipt(gateway_with(model), "extract.fast", image)

    spec, request = model.calls[0]
    assert spec.model == "fake-1"
    assert request.parts[0] == image
    assert request.json_schema == RECEIPT_SCHEMA
    assert result.extraction.total_price == "33.000"
    assert result.extraction.items[0].name == "COFFEE"
    assert result.prompt_version == "receipt_v1"


@pytest.mark.parametrize(
    ("reply", "problem"),
    [
        ("not json", "reply"),
        (json.dumps({**VALID_REPLY, "total_price": 33}), "total_price"),
        (json.dumps({k: v for k, v in VALID_REPLY.items() if k != "tax_price"}), "tax_price"),
        (json.dumps({**VALID_REPLY, "tip": "1.000"}), "tip"),
    ],
)
async def test_a_reply_that_breaks_the_schema_is_an_error(reply: str, problem: str) -> None:
    with pytest.raises(InvalidResponseError, match=problem):
        await extract_receipt(
            gateway_with(FakeModel(reply)), "extract.fast", ImagePart(b"x", "image/jpeg")
        )
