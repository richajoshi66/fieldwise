"""Extract document fields from an image with a schema-constrained model call.

The reply is validated against the same Pydantic model that produced the
schema. A reply that does not validate is an error, never a partial result.
"""

from dataclasses import dataclass
from importlib import resources

from pydantic import BaseModel, ValidationError

from fieldwise.ai.gateway import ModelGateway
from fieldwise.ai.port import ImagePart, InvalidResponseError, StructuredRequest, StructuredResponse
from fieldwise.ai.schema import response_schema
from fieldwise.pipeline.freight import FreightInvoiceExtraction
from fieldwise.pipeline.receipt import ReceiptExtraction

PROMPT_VERSION = "receipt_v1"
RECEIPT_SCHEMA = response_schema(ReceiptExtraction)
FREIGHT_PROMPT_VERSION = "freight_invoice_v1"
FREIGHT_SCHEMA = response_schema(FreightInvoiceExtraction)


def load_prompt(version: str) -> str:
    return (
        resources.files("fieldwise.pipeline")
        .joinpath("prompts", f"{version}.md")
        .read_text(encoding="utf-8")
    )


def _parse[T: BaseModel](model: type[T], text: str, schema_name: str) -> T:
    try:
        return model.model_validate_json(text)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'reply'}: {err['msg']}"
            for err in exc.errors()[:5]
        )
        raise InvalidResponseError(
            f"reply does not match the {schema_name} schema: {problems}"
        ) from None


@dataclass(frozen=True)
class ReceiptResult:
    extraction: ReceiptExtraction
    response: StructuredResponse
    prompt_version: str


def receipt_request(image: ImagePart, prompt_version: str = PROMPT_VERSION) -> StructuredRequest:
    return StructuredRequest(
        instructions=load_prompt(prompt_version),
        parts=(image, "Extract the fields from this receipt."),
        json_schema=RECEIPT_SCHEMA,
        prompt_version=prompt_version,
    )


async def extract_receipt(
    gateway: ModelGateway, model: str, image: ImagePart, prompt_version: str = PROMPT_VERSION
) -> ReceiptResult:
    response = await gateway.generate(model, receipt_request(image, prompt_version))
    extraction = _parse(ReceiptExtraction, response.text, "receipt")
    return ReceiptResult(extraction, response, prompt_version)


@dataclass(frozen=True)
class FreightInvoiceResult:
    extraction: FreightInvoiceExtraction
    response: StructuredResponse
    prompt_version: str


def freight_invoice_request(
    image: ImagePart, prompt_version: str = FREIGHT_PROMPT_VERSION
) -> StructuredRequest:
    return StructuredRequest(
        instructions=load_prompt(prompt_version),
        parts=(image, "Extract the fields from this commercial invoice."),
        json_schema=FREIGHT_SCHEMA,
        prompt_version=prompt_version,
    )


async def extract_freight_invoice(
    gateway: ModelGateway,
    model: str,
    image: ImagePart,
    prompt_version: str = FREIGHT_PROMPT_VERSION,
) -> FreightInvoiceResult:
    response = await gateway.generate(model, freight_invoice_request(image, prompt_version))
    extraction = _parse(FreightInvoiceExtraction, response.text, "commercial invoice")
    return FreightInvoiceResult(extraction, response, prompt_version)
