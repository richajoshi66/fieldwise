import base64
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from fieldwise.ai.adapters.gemini import GeminiAdapter, build_body, parse_reply, retry_delay
from fieldwise.ai.port import (
    ConfigurationError,
    ImagePart,
    InvalidResponseError,
    ModelSpec,
    ModelUnavailableError,
    RateLimitedError,
    StructuredRequest,
)

SPEC = ModelSpec("extract.fast", "gemini", "test-model")
SCHEMA = {"type": "object", "properties": {"total": {"type": "string"}}}
REQUEST = StructuredRequest(
    instructions="Transcribe the receipt.",
    parts=(ImagePart(b"\x89PNG-bytes", "image/png"), "Extract the fields."),
    json_schema=SCHEMA,
    prompt_version="v1",
)


def ok_payload(text: str = '{"total": "60.000"}', **extra: Any) -> dict[str, Any]:
    return {
        "candidates": [
            {
                "content": {"parts": [{"text": "thinking...", "thought": True}, {"text": text}]},
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 120,
            "candidatesTokenCount": 15,
            "thoughtsTokenCount": 40,
        },
        "modelVersion": "test-model-001",
        **extra,
    }


def rate_limited(delay: str | None = None, header: str | None = None) -> httpx2.Response:
    details = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}]
    body = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota"}}
    if delay is not None:
        body["error"]["details"] = details
    headers = {"retry-after": header} if header is not None else {}
    return httpx2.Response(429, json=body, headers=headers)


class Recorder:
    """A transport that replays scripted responses and records each request."""

    def __init__(self, *responses: httpx2.Response | Exception) -> None:
        self.responses = list(responses)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def make_adapter(recorder: Recorder, sleeps: list[float], **kwargs: Any) -> GeminiAdapter:
    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(recorder))
    return GeminiAdapter("secret-key", client=client, sleep=fake_sleep, **kwargs)


def test_body_carries_instructions_image_text_and_schema() -> None:
    body = build_body(SPEC, REQUEST)

    assert body["systemInstruction"] == {"parts": [{"text": "Transcribe the receipt."}]}
    image, text = body["contents"][0]["parts"]
    assert image["inlineData"]["mimeType"] == "image/png"
    assert base64.b64decode(image["inlineData"]["data"]) == b"\x89PNG-bytes"
    assert text == {"text": "Extract the fields."}
    config = body["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"] == SCHEMA
    assert config["temperature"] == 0
    assert "thinkingConfig" not in config


def test_thinking_level_is_sent_only_when_configured() -> None:
    spec = ModelSpec("extract.strong", "gemini", "m", {"thinking_level": "low"})

    assert build_body(spec, REQUEST)["generationConfig"]["thinkingConfig"] == {
        "thinkingLevel": "low"
    }


def test_sampling_options_are_sent_as_numbers() -> None:
    spec = ModelSpec("extract.fast.sample", "gemini", "m", {"temperature": "1.0", "seed": "17"})

    config = build_body(spec, REQUEST)["generationConfig"]

    assert config["temperature"] == 1.0
    assert config["seed"] == 17


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"top_k": "5"}, "unsupported Gemini option"),
        ({"temperature": "warm"}, "invalid option value"),
        ({"seed": "1.5"}, "invalid option value"),
    ],
)
def test_bad_options_are_configuration_errors(options: dict[str, str], message: str) -> None:
    spec = ModelSpec("extract.odd", "gemini", "m", options)

    with pytest.raises(ConfigurationError, match=message):
        build_body(spec, REQUEST)


def test_reply_text_skips_thought_parts_and_reports_usage() -> None:
    text, usage, version = parse_reply(ok_payload(), "test-model")

    assert text == '{"total": "60.000"}'
    assert (usage.input_tokens, usage.output_tokens, usage.thinking_tokens) == (120, 15, 40)
    assert version == "test-model-001"


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"promptFeedback": {"blockReason": "SAFETY"}}, "SAFETY"),
        ({"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": []}}]}, "MAX_TOKENS"),
        (
            {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": " "}]}}]},
            "empty",
        ),
    ],
)
def test_unusable_replies_are_errors(payload: dict[str, Any], message: str) -> None:
    with pytest.raises(InvalidResponseError, match=message):
        parse_reply(payload, "test-model")


async def test_a_successful_call_sends_the_key_in_a_header_only() -> None:
    recorder = Recorder(httpx2.Response(200, json=ok_payload()))
    sleeps: list[float] = []
    adapter = make_adapter(recorder, sleeps)

    response = await adapter.generate(SPEC, REQUEST)

    sent = recorder.requests[0]
    assert sent.headers["x-goog-api-key"] == "secret-key"
    assert "secret-key" not in str(sent.url)
    assert str(sent.url).endswith("/models/test-model:generateContent")
    assert json.loads(sent.content)["generationConfig"]["temperature"] == 0
    assert response.text == '{"total": "60.000"}'
    assert response.attempts == 1
    assert sleeps == []
    await adapter.aclose()


async def test_a_rate_limit_waits_as_the_provider_asks_then_succeeds() -> None:
    recorder = Recorder(rate_limited(delay="3s"), httpx2.Response(200, json=ok_payload()))
    sleeps: list[float] = []

    response = await make_adapter(recorder, sleeps).generate(SPEC, REQUEST)

    assert sleeps == [3.0]
    assert response.attempts == 2


async def test_server_errors_back_off_exponentially() -> None:
    recorder = Recorder(
        httpx2.Response(503, json={"error": {"status": "UNAVAILABLE"}}),
        httpx2.Response(500, text="oops"),
        httpx2.Response(200, json=ok_payload()),
    )
    sleeps: list[float] = []

    response = await make_adapter(recorder, sleeps, backoff_seconds=2).generate(SPEC, REQUEST)

    assert sleeps == [2.0, 4.0]
    assert response.attempts == 3


async def test_a_wait_beyond_the_budget_fails_at_once() -> None:
    recorder = Recorder(rate_limited(delay="3600s"))
    sleeps: list[float] = []

    with pytest.raises(RateLimitedError, match="1 attempt") as raised:
        await make_adapter(recorder, sleeps, max_total_wait_seconds=60).generate(SPEC, REQUEST)

    assert raised.value.retry_after_seconds == 3600
    assert sleeps == []


async def test_repeated_rate_limits_end_as_rate_limited() -> None:
    recorder = Recorder(*(rate_limited(header="1") for _ in range(3)))
    sleeps: list[float] = []

    with pytest.raises(RateLimitedError, match="3 attempt"):
        await make_adapter(recorder, sleeps, max_attempts=3).generate(SPEC, REQUEST)

    assert sleeps == [1.0, 1.0]


async def test_repeated_timeouts_end_as_unavailable() -> None:
    recorder = Recorder(*(httpx2.ReadTimeout("slow") for _ in range(2)))
    sleeps: list[float] = []

    with pytest.raises(ModelUnavailableError, match="ReadTimeout"):
        await make_adapter(recorder, sleeps, max_attempts=2).generate(SPEC, REQUEST)

    assert sleeps == [2.0]


async def test_a_rejected_request_is_not_retried() -> None:
    bad = httpx2.Response(400, json={"error": {"status": "INVALID_ARGUMENT", "message": "schema"}})
    recorder = Recorder(bad)
    sleeps: list[float] = []

    with pytest.raises(InvalidResponseError, match="INVALID_ARGUMENT: schema"):
        await make_adapter(recorder, sleeps).generate(SPEC, REQUEST)

    assert len(recorder.requests) == 1


@pytest.mark.parametrize(
    ("make_response", "expected"),
    [
        (lambda: rate_limited(header="7"), 7.0),
        (lambda: rate_limited(header="soon", delay="5s"), 5.0),
        (lambda: rate_limited(delay="1.5s"), 1.5),
        (lambda: rate_limited(), None),
        (lambda: httpx2.Response(503, text="not json"), None),
    ],
)
def test_retry_delay_reads_the_header_then_the_body(
    make_response: Callable[[], httpx2.Response], expected: float | None
) -> None:
    assert retry_delay(make_response()) == expected
