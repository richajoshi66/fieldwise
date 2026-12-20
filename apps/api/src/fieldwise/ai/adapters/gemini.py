"""Gemini adapter for schema-constrained generation over the REST API.

Retry policy
------------
* 429, 500, 502, 503, 504 and transport timeouts are retried.
* The wait is the provider's own hint when it gives one (``Retry-After`` or a
  ``RetryInfo.retryDelay`` in the error body), otherwise exponential backoff.
* The total time spent waiting is capped. If the next wait would exceed the
  cap (a daily quota, say), the call fails at once instead of sleeping.

The API key travels in the ``x-goog-api-key`` header, never in the URL, so it
cannot end up in access logs or exception messages.
"""

import asyncio
import base64
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

import httpx2

from fieldwise.ai.port import (
    ConfigurationError,
    ImagePart,
    InvalidResponseError,
    ModelSpec,
    ModelUnavailableError,
    RateLimitedError,
    StructuredRequest,
    StructuredResponse,
    Usage,
)

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
_DURATION = re.compile(r"^(\d+(?:\.\d+)?)s$")

Sleep = Callable[[float], Awaitable[None]]


SUPPORTED_OPTIONS = frozenset({"thinking_level", "temperature", "seed"})


def _generation_options(spec: ModelSpec) -> dict[str, Any]:
    unknown = sorted(set(spec.options) - SUPPORTED_OPTIONS)
    if unknown:
        raise ConfigurationError(
            f"{spec.logical_name}: unsupported Gemini option(s) {', '.join(unknown)}"
        )
    options: dict[str, Any] = {"temperature": 0.0}
    try:
        if "temperature" in spec.options:
            options["temperature"] = float(spec.options["temperature"])
        if "seed" in spec.options:
            options["seed"] = int(spec.options["seed"])
    except ValueError as exc:
        raise ConfigurationError(f"{spec.logical_name}: invalid option value: {exc}") from None
    if "thinking_level" in spec.options:
        options["thinkingConfig"] = {"thinkingLevel": spec.options["thinking_level"]}
    return options


def build_body(spec: ModelSpec, request: StructuredRequest) -> dict[str, Any]:
    """Translate a provider-neutral request into a ``generateContent`` body."""
    parts: list[dict[str, Any]] = []
    for part in request.parts:
        if isinstance(part, ImagePart):
            encoded = base64.b64encode(part.data).decode("ascii")
            parts.append({"inlineData": {"mimeType": part.mime_type, "data": encoded}})
        else:
            parts.append({"text": part})

    generation_config: dict[str, Any] = {
        "responseMimeType": "application/json",
        "responseJsonSchema": dict(request.json_schema),
        **_generation_options(spec),
    }

    return {
        "systemInstruction": {"parts": [{"text": request.instructions}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": generation_config,
    }


def parse_reply(payload: Mapping[str, Any], model: str) -> tuple[str, Usage, str]:
    """Return (text, usage, provider model version) or raise ``InvalidResponseError``."""
    candidates = payload.get("candidates") or []
    if not candidates:
        reason = (payload.get("promptFeedback") or {}).get("blockReason", "no candidates")
        raise InvalidResponseError(f"{model} returned no answer: {reason}")

    candidate = candidates[0]
    finish = candidate.get("finishReason", "UNKNOWN")
    if finish != "STOP":
        raise InvalidResponseError(f"{model} stopped early: {finish}")

    parts = (candidate.get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
    if not text.strip():
        raise InvalidResponseError(f"{model} returned an empty answer")

    meta = payload.get("usageMetadata") or {}
    usage = Usage(
        input_tokens=int(meta.get("promptTokenCount", 0)),
        output_tokens=int(meta.get("candidatesTokenCount", 0)),
        thinking_tokens=int(meta.get("thoughtsTokenCount", 0)),
    )
    return text, usage, str(payload.get("modelVersion") or model)


def retry_delay(response: httpx2.Response) -> float | None:
    """The provider's suggested wait in seconds, if it gave one."""
    header = response.headers.get("retry-after")
    if header is not None:
        try:
            return max(0.0, float(header))
        except ValueError:
            pass
    try:
        details = response.json().get("error", {}).get("details", [])
    except ValueError:
        return None
    for detail in details:
        match = _DURATION.match(str(detail.get("retryDelay", "")))
        if match:
            return float(match.group(1))
    return None


def _error_message(response: httpx2.Response) -> str:
    try:
        error = response.json().get("error", {})
        return f"{error.get('status', response.status_code)}: {error.get('message', '')}"[:300]
    except ValueError:
        return f"HTTP {response.status_code}"


class GeminiAdapter:
    def __init__(
        self,
        api_key: str,
        *,
        client: httpx2.AsyncClient | None = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout_seconds: float = 180.0,
        max_attempts: int = 4,
        max_total_wait_seconds: float = 120.0,
        backoff_seconds: float = 2.0,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._api_key = api_key
        self._client = client or httpx2.AsyncClient(timeout=timeout_seconds)
        self._base_url = base_url.rstrip("/")
        self._max_attempts = max_attempts
        self._max_total_wait = max_total_wait_seconds
        self._backoff = backoff_seconds
        self._sleep = sleep

    async def aclose(self) -> None:
        await self._client.aclose()

    async def generate(self, spec: ModelSpec, request: StructuredRequest) -> StructuredResponse:
        url = f"{self._base_url}/models/{spec.model}:generateContent"
        headers = {"x-goog-api-key": self._api_key, "content-type": "application/json"}
        body = build_body(spec, request)

        waited = 0.0
        started = time.perf_counter()
        attempt = 0
        while True:
            attempt += 1
            rate_limited, failure, suggested = False, "", None
            try:
                response = await self._client.post(url, headers=headers, json=body)
            except httpx2.TransportError as exc:
                failure = f"transport error: {type(exc).__name__}"
            else:
                if response.status_code == 200:
                    text, usage, version = parse_reply(response.json(), spec.model)
                    latency_ms = (time.perf_counter() - started) * 1000
                    return StructuredResponse(text, usage, version, latency_ms, attempt)
                if response.status_code not in RETRYABLE_STATUS:
                    raise InvalidResponseError(
                        f"{spec.model} rejected the request: {_error_message(response)}"
                    )
                rate_limited = response.status_code == 429
                failure, suggested = _error_message(response), retry_delay(response)

            delay = suggested if suggested is not None else self._backoff * 2 ** (attempt - 1)
            if attempt >= self._max_attempts or waited + delay > self._max_total_wait:
                message = f"{spec.model} failed after {attempt} attempt(s): {failure}"
                if rate_limited:
                    raise RateLimitedError(message, suggested)
                raise ModelUnavailableError(message)
            await self._sleep(delay)
            waited += delay
