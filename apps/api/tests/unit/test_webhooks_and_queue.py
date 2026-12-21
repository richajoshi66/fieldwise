"""Webhook signatures, the sender, which URLs may be subscribed, and job retry rules."""

import json
import time
from collections.abc import Iterable
from datetime import timedelta

import httpx2
import pytest

from fieldwise.features.webhooks.urls import Resolver, UnsafeUrlError, check_webhook_url
from fieldwise.integrations.webhooks import WebhookSender, encode, sign, verify_signature
from fieldwise.jobs import queue
from fieldwise.store.tables import Job

SECRET = "whsec_test"  # noqa: S105 - a test value


class TestSignatures:
    def test_a_receiver_accepts_what_the_sender_signed(self) -> None:
        body = encode({"type": "document.completed"})
        header = sign(SECRET, int(time.time()), body)
        assert verify_signature(SECRET, header, body)

    def test_a_changed_body_is_rejected(self) -> None:
        header = sign(SECRET, int(time.time()), b'{"a":1}')
        assert not verify_signature(SECRET, header, b'{"a":2}')

    def test_another_secret_is_rejected(self) -> None:
        body = b"{}"
        assert not verify_signature("whsec_other", sign(SECRET, int(time.time()), body), body)

    def test_an_old_signature_is_rejected_so_requests_cannot_be_replayed(self) -> None:
        body = b"{}"
        header = sign(SECRET, 1_000, body)
        assert verify_signature(SECRET, header, body, now=1_200)
        assert not verify_signature(SECRET, header, body, now=1_000 + 301)

    @pytest.mark.parametrize("header", ["", "t=abc,v1=00", "v1=00", "t=1"])
    def test_a_malformed_header_is_rejected(self, header: str) -> None:
        assert not verify_signature(SECRET, header, b"{}", now=1)

    def test_the_body_is_compact_sorted_json(self) -> None:
        assert encode({"b": 1, "a": [1, 2]}) == b'{"a":[1,2],"b":1}'


class TestSender:
    async def test_a_delivery_is_signed_and_identified(self) -> None:
        seen: list[httpx2.Request] = []

        def receiver(request: httpx2.Request) -> httpx2.Response:
            seen.append(request)
            return httpx2.Response(204)

        sender = WebhookSender(httpx2.AsyncClient(transport=httpx2.MockTransport(receiver)))
        outcome = await sender.send(
            "https://example.test/hook", SECRET, "document.processed", "d-1", {"type": "x"}
        )
        await sender.aclose()
        assert outcome.delivered
        assert outcome.status_code == 204
        assert outcome.error is None
        request = seen[0]
        assert request.headers["Fieldwise-Event"] == "document.processed"
        assert request.headers["Fieldwise-Delivery"] == "d-1"
        assert verify_signature(SECRET, request.headers["Fieldwise-Signature"], request.content)
        assert json.loads(request.content) == {"type": "x"}

    async def test_a_non_2xx_answer_is_not_delivered(self) -> None:
        sender = WebhookSender(
            httpx2.AsyncClient(transport=httpx2.MockTransport(lambda _: httpx2.Response(503)))
        )
        outcome = await sender.send("https://example.test/hook", SECRET, "e", "d", {})
        assert (outcome.delivered, outcome.status_code, outcome.error) == (False, 503, "HTTP 503")

    async def test_a_network_failure_is_recorded_by_kind_only(self) -> None:
        def refuse(request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ConnectError("refused", request=request)

        sender = WebhookSender(httpx2.AsyncClient(transport=httpx2.MockTransport(refuse)))
        outcome = await sender.send("https://example.test/hook", SECRET, "e", "d", {})
        assert (outcome.delivered, outcome.status_code, outcome.error) == (
            False,
            None,
            "ConnectError",
        )


def resolver(*addresses: str) -> Resolver:
    async def resolve(_host: str, _port: int) -> Iterable[str]:
        return addresses

    return resolve


async def failing_resolve(_host: str, _port: int) -> Iterable[str]:
    raise OSError("no such host")


class TestWebhookUrls:
    async def test_a_public_https_url_is_accepted(self) -> None:
        url = "https://hooks.example.com/fieldwise"
        assert await check_webhook_url(url, allow_private=False, resolve=resolver("93.184.215.14"))

    @pytest.mark.parametrize(
        ("url", "addresses", "reason"),
        [
            ("http://hooks.example.com/x", ("93.184.215.14",), "https"),
            ("https:///x", (), "no host"),
            ("https://user:pw@hooks.example.com/x", ("93.184.215.14",), "credentials"),
            ("https://localhost/x", ("127.0.0.1",), "public"),
            ("https://internal.example.com/x", ("10.0.0.7",), "public"),
            ("https://metadata.example.com/x", ("169.254.169.254",), "public"),
            ("https://mixed.example.com/x", ("93.184.215.14", "192.168.1.2"), "public"),
            ("https://v6.example.com/x", ("::1",), "public"),
            ("https://nothing.example.com/x", (), "public"),
        ],
    )
    async def test_urls_that_could_reach_private_networks_are_refused(
        self, url: str, addresses: tuple[str, ...], reason: str
    ) -> None:
        with pytest.raises(UnsafeUrlError, match=reason):
            await check_webhook_url(url, allow_private=False, resolve=resolver(*addresses))

    async def test_a_host_that_does_not_resolve_is_refused(self) -> None:
        with pytest.raises(UnsafeUrlError, match="does not resolve"):
            await check_webhook_url(
                "https://gone.example.com", allow_private=False, resolve=failing_resolve
            )

    async def test_local_development_may_use_http_and_private_hosts(self) -> None:
        url = "http://localhost:9000/hook"
        assert await check_webhook_url(url, allow_private=True, resolve=failing_resolve) == url


def job(attempts: int, max_attempts: int = 3) -> Job:
    return Job(status="running", attempts=attempts, max_attempts=max_attempts)


class TestJobRetries:
    def test_backoff_doubles_from_the_base_and_stops_at_the_cap(self) -> None:
        base, cap = timedelta(seconds=30), timedelta(minutes=5)
        delays = [queue.backoff(n, base, cap) for n in range(1, 7)]
        assert [d.total_seconds() for d in delays] == [30, 60, 120, 240, 300, 300]

    def test_a_failed_attempt_is_queued_again_after_the_backoff(self) -> None:
        j = job(attempts=1)
        before = queue.now()
        assert queue.retry_or_fail(j, "ModelUnavailableError: down") is False
        assert j.status == "queued"
        assert j.last_error == "ModelUnavailableError: down"
        assert j.run_after >= before + queue.BASE_DELAY

    def test_a_rate_limit_waits_at_least_as_long_as_the_provider_asked(self) -> None:
        j = job(attempts=1)
        before = queue.now()
        queue.retry_or_fail(j, "RateLimitedError", timedelta(minutes=20))
        assert j.run_after >= before + timedelta(minutes=20)

    def test_the_last_attempt_fails_the_job(self) -> None:
        j = job(attempts=3)
        assert queue.retry_or_fail(j, "boom") is True
        assert j.status == "failed"

    def test_a_permanent_failure_ends_the_job_at_once(self) -> None:
        j = job(attempts=1)
        queue.fail(j, "ConfigurationError: no adapter")
        assert j.status == "failed"

    def test_success_clears_the_last_error(self) -> None:
        j = job(attempts=2)
        j.last_error = "earlier"
        queue.succeed(j)
        assert j.status == "succeeded"
        assert j.last_error is None
