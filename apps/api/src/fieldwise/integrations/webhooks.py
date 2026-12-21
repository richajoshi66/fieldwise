"""Sending webhook deliveries, signed so the receiver can trust them.

Each request carries::

    Fieldwise-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<body>">
    Fieldwise-Event: document.completed
    Fieldwise-Delivery: <delivery id>

The receiver recomputes the HMAC with the subscription's secret over the raw
body and rejects the request if it differs or if ``t`` is too old (replay).
``verify_signature`` is the reference implementation of that check.
"""

import hashlib
import hmac
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx2

TOLERANCE_SECONDS = 300


def sign(secret: str, timestamp: int, body: bytes) -> str:
    message = f"{timestamp}.".encode() + body
    digest = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def verify_signature(
    secret: str,
    header: str,
    body: bytes,
    now: float | None = None,
    tolerance: int = TOLERANCE_SECONDS,
) -> bool:
    try:
        parts = dict(item.split("=", 1) for item in header.split(","))
        timestamp = int(parts["t"])
        given = parts["v1"]
    except (KeyError, ValueError):
        return False
    if abs((now if now is not None else time.time()) - timestamp) > tolerance:
        return False
    expected = sign(secret, timestamp, body).split("v1=", 1)[1]
    return hmac.compare_digest(given, expected)


def encode(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()


@dataclass(frozen=True)
class Outcome:
    delivered: bool
    status_code: int | None
    error: str | None


class WebhookSender:
    def __init__(self, client: httpx2.AsyncClient | None = None, timeout_seconds: float = 10.0):
        # Redirects are not followed: a subscriber's URL is checked when it is
        # registered, and a redirect could point somewhere that was not.
        self._client = client or httpx2.AsyncClient(timeout=timeout_seconds, follow_redirects=False)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def send(
        self, url: str, secret: str, event: str, delivery_id: str, payload: Mapping[str, Any]
    ) -> Outcome:
        body = encode(payload)
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Fieldwise-Webhooks/1",
            "Fieldwise-Event": event,
            "Fieldwise-Delivery": delivery_id,
            "Fieldwise-Signature": sign(secret, int(time.time()), body),
        }
        try:
            response = await self._client.post(url, content=body, headers=headers)
        except httpx2.HTTPError as error:
            return Outcome(False, None, type(error).__name__)
        if 200 <= response.status_code < 300:
            return Outcome(True, response.status_code, None)
        return Outcome(False, response.status_code, f"HTTP {response.status_code}")
