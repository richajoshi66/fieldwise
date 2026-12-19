"""The model port: what the rest of the code may ask a language model to do.

Features and the pipeline depend on these types only. Provider details (URLs,
request shapes, retry headers) stay in ``fieldwise.ai.adapters``.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ImagePart:
    data: bytes
    mime_type: str


Part = str | ImagePart


@dataclass(frozen=True)
class ModelSpec:
    """A concrete model, resolved from a logical name by the catalogue."""

    logical_name: str
    provider: str
    model: str
    options: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class StructuredRequest:
    """Ask for one JSON object that conforms to ``json_schema``."""

    instructions: str
    parts: Sequence[Part]
    json_schema: Mapping[str, Any]
    prompt_version: str


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    thinking_tokens: int = 0


@dataclass(frozen=True)
class StructuredResponse:
    text: str
    usage: Usage
    provider_model: str
    latency_ms: float
    attempts: int = 1


class StructuredModel(Protocol):
    """Anything that can turn a request into a schema-conforming JSON reply."""

    async def generate(self, spec: ModelSpec, request: StructuredRequest) -> StructuredResponse:
        """Return the model's reply, or raise a ``ModelError``."""
        ...


class ModelError(Exception):
    """A model call failed. Subclasses say how."""


class RateLimitedError(ModelError):
    """The provider refused for quota or rate reasons and a retry within budget is not possible."""

    def __init__(self, message: str, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class ModelUnavailableError(ModelError):
    """The provider failed or timed out after every allowed attempt."""


class InvalidResponseError(ModelError):
    """The provider answered, but not with a usable reply."""


class ConfigurationError(ModelError):
    """The model cannot be called as configured, for example a missing key or unknown name."""
