"""Extract receipt fields from an image with a schema-constrained model call.

The reply is validated against the same Pydantic model that produced the
schema. A reply that does not validate is an error, never a partial result.
"""

from dataclasses import dataclass
from importlib import resources

from pydantic import ValidationError

from fieldwise.ai.gateway import ModelGateway
from fieldwise.ai.port import ImagePart, InvalidResponseError, StructuredRequest, StructuredResponse
from fieldwise.ai.schema import response_schema
from fieldwise.pipeline.receipt import ReceiptExtraction

PROMPT_VERSION = "receipt_v1"
RECEIPT_SCHEMA = response_schema(ReceiptExtraction)


def load_prompt(version: str) -> str:
    return (
        resources.files("fieldwise.pipeline")
        .joinpath("prompts", f"{version}.md")
        .read_text(encoding="utf-8")
    )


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
    try:
        extraction = ReceiptExtraction.model_validate_json(response.text)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'reply'}: {err['msg']}"
            for err in exc.errors()[:5]
        )
        raise InvalidResponseError(f"reply does not match the receipt schema: {problems}") from None
    return ReceiptResult(extraction, response, prompt_version)
