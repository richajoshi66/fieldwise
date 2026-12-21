"""Uploads, the processing worker, webhook subscriptions and their delivery,
end to end against PostgreSQL."""

import asyncio
import sys
import uuid
from collections.abc import Awaitable, Callable, Iterator
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from fieldwise.ai.catalog import ModelCatalog
from fieldwise.ai.gateway import ModelGateway
from fieldwise.ai.port import ModelUnavailableError, RateLimitedError
from fieldwise.core.settings import Settings
from fieldwise.integrations.webhooks import WebhookSender, verify_signature
from fieldwise.jobs import queue
from fieldwise.jobs.worker import (
    DELIVERY_ATTEMPTS,
    WorkerContext,
    deliver_next,
    process_next_job,
    run_once,
)
from fieldwise.main import create_app
from fieldwise.pipeline.ocr import NoOcr
from fieldwise.store.files import LocalFileStore
from fieldwise.store.tables import Job, Policy, WebhookDelivery
from tests.db.factories import processed, seed
from tests.fakes import CATALOG, RECEIPT, ScriptedModel, gateway, page, reply

Receiver = Callable[[httpx2.Request], httpx2.Response]


def ok(_: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(200)


def work[T](
    settings: Settings,
    step: Callable[[WorkerContext, async_sessionmaker[AsyncSession]], Awaitable[T]],
    model: ScriptedModel | None = None,
    receiver: Receiver = ok,
    model_gateway: ModelGateway | None = None,
) -> T:
    """Run one worker step against the test database, on its own event loop."""

    async def run() -> T:
        assert settings.database_url is not None
        engine = create_async_engine(settings.database_url.get_secret_value(), poolclass=NullPool)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        sender = WebhookSender(httpx2.AsyncClient(transport=httpx2.MockTransport(receiver)))
        context = WorkerContext(
            sessionmaker=sessions,
            files=LocalFileStore(settings.storage_dir),
            gateway=model_gateway or gateway(model or ScriptedModel(reply(RECEIPT))),
            ocr=NoOcr(),
            sender=sender,
        )
        try:
            return await step(context, sessions)
        finally:
            await sender.aclose()
            await engine.dispose()

    return asyncio.run(run())


async def next_job(context: WorkerContext, _: Any) -> bool:
    return await process_next_job(context)


async def next_delivery(context: WorkerContext, _: Any) -> bool:
    return await deliver_next(context)


def upload(
    client: TestClient, data: bytes | None = None, document_type: str = "receipt", **kw: Any
) -> Any:
    return client.post(
        "/v1/documents",
        files={"file": ("Lunch receipt.png", data if data is not None else page(), "image/png")},
        data={"document_type": document_type},
        **kw,
    )


def subscribe(client: TestClient, *events: str) -> dict[str, Any]:
    response = client.post(
        "/v1/webhooks", json={"url": "http://localhost:9000/hook", "events": list(events)}
    )
    assert response.status_code == 201
    body: dict[str, Any] = response.json()
    return body


def deliveries(client: TestClient, hook: dict[str, Any]) -> list[dict[str, Any]]:
    body: list[dict[str, Any]] = client.get(f"/v1/webhooks/{hook['id']}/deliveries").json()
    return body


async def _set(sessions: async_sessionmaker[AsyncSession], statement: Any) -> None:
    async with sessions() as session:
        await session.execute(statement)
        await session.commit()


@pytest.fixture
def client_with(empty_db: str, tmp_path: Path) -> Iterator[Callable[..., TestClient]]:
    """A client whose settings a test chooses."""
    clients: list[TestClient] = []

    def make(**overrides: Any) -> TestClient:
        values: dict[str, Any] = {
            "env": "test",
            "database_url": empty_db,
            "storage_dir": tmp_path / "files",
            **overrides,
        }
        settings = Settings(_env_file=None, **values)
        client = TestClient(create_app(settings))
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)


class TestUploads:
    def test_an_upload_is_stored_queued_and_visible_before_it_is_read(
        self, db_client: TestClient
    ) -> None:
        response = upload(db_client)
        assert response.status_code == 202
        body = response.json()
        assert body["status"] == "received"
        assert body["duplicate"] is False
        assert response.headers["Location"] == body["url"] == f"/v1/documents/{body['id']}"

        document = db_client.get(body["url"]).json()
        assert document["reference"] == "Lunch receipt"
        assert document["source"] == "upload"
        assert (document["fields_total"], document["fields"]) == (0, [])
        assert document["job"]["status"] == "queued"
        assert document["job"]["attempts"] == 0
        assert (document["page"]["width"], document["page"]["height"]) == (400, 600)

        queue_page = db_client.get("/v1/documents", params={"status": "received"}).json()
        assert [d["id"] for d in queue_page["items"]] == [body["id"]]
        image = db_client.get(document["page"]["image_url"])
        assert image.headers["content-type"] == "image/jpeg"

    def test_the_same_file_twice_returns_the_first_document(self, db_client: TestClient) -> None:
        first = upload(db_client).json()
        again = upload(db_client)
        assert again.status_code == 200
        assert again.json()["id"] == first["id"]
        assert again.json()["duplicate"] is True
        assert db_client.get("/v1/documents").json()["total"] == 1

    def test_an_upload_over_the_size_limit_is_refused(
        self, client_with: Callable[..., TestClient]
    ) -> None:
        response = upload(client_with(max_upload_bytes=500))
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "upload_too_large"

    def test_a_file_that_is_not_a_supported_image_is_refused(self, db_client: TestClient) -> None:
        response = upload(db_client, b"%PDF-1.7")
        assert response.status_code == 415
        assert response.json()["error"]["code"] == "unsupported_image"
        assert db_client.get("/v1/documents").json()["total"] == 0

    def test_a_type_without_a_fitted_confidence_model_is_refused(
        self, db_client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The package re-exports ``router``, which hides the module of the same name.
        module = sys.modules["fieldwise.features.documents.router"]
        monkeypatch.setattr(module, "scoring_for", lambda _: None)
        response = upload(db_client)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "document_type_unavailable"

    def test_an_unknown_document_type_is_a_validation_error(self, db_client: TestClient) -> None:
        assert upload(db_client, document_type="passport").status_code == 422

    def test_with_an_admin_token_set_uploads_and_webhooks_need_it(
        self, client_with: Callable[..., TestClient]
    ) -> None:
        client = client_with(admin_token="s3cret-token")  # noqa: S106 - a test value
        assert upload(client).status_code == 401
        assert client.get("/v1/webhooks").json()["error"]["code"] == "unauthorized"
        authorised = {"Authorization": "Bearer s3cret-token"}
        assert upload(client, headers=authorised).status_code == 202
        assert client.get("/v1/webhooks", headers=authorised).status_code == 200
        # Reading documents stays open: the token guards what costs money or reaches out.
        assert client.get("/v1/documents").status_code == 200


class TestWorker:
    def test_a_job_reads_the_page_decides_every_field_and_announces_it(
        self, db_client: TestClient, db_settings: Settings
    ) -> None:
        hook = subscribe(db_client, "document.processed", "document.completed")
        document_id = upload(db_client).json()["id"]
        assert work(db_settings, next_job) is True

        document = db_client.get(f"/v1/documents/{document_id}").json()
        assert document["status"] in ("needs_review", "completed")
        assert document["fields_total"] == 8
        assert document["job"]["status"] == "succeeded"
        assert document["job"]["attempts"] == 1
        assert document["job"]["next_attempt_at"] is None
        assert document["items"] == RECEIPT["items"]
        assert document["threshold"] is not None  # the policy was created for the type
        events = [d["event"] for d in deliveries(db_client, hook)]
        expected = ["document.processed"] + (
            ["document.completed"] if document["status"] == "completed" else []
        )
        assert sorted(events) == sorted(expected)

    def test_a_page_read_with_every_field_accepted_completes_straight_through(
        self, db_client: TestClient, db_settings: Settings
    ) -> None:
        hook = subscribe(db_client, "document.processed", "document.completed")

        async def accept_everything(
            _: WorkerContext, sessions: async_sessionmaker[AsyncSession]
        ) -> None:
            async with sessions() as session:
                session.add(
                    Policy(
                        document_type="receipt",
                        confidence_model="receipt_v1-cord-mild",
                        target_accuracy=Decimal("0.6"),
                        threshold=Decimal("0"),
                    )
                )
                await session.commit()

        work(db_settings, accept_everything)
        document_id = upload(db_client).json()["id"]
        work(db_settings, next_job)
        document = db_client.get(f"/v1/documents/{document_id}").json()
        assert (document["status"], document["auto_accepted"]) == ("completed", 8)
        assert sorted(d["event"] for d in deliveries(db_client, hook)) == [
            "document.completed",
            "document.processed",
        ]

    def test_a_rate_limited_job_waits_and_tries_again(
        self, db_client: TestClient, db_settings: Settings
    ) -> None:
        document_id = upload(db_client).json()["id"]
        before = queue.now()
        work(db_settings, next_job, ScriptedModel(RateLimitedError("quota", 600.0)))
        document = db_client.get(f"/v1/documents/{document_id}").json()
        assert document["status"] == "received"
        job = document["job"]
        assert (job["status"], job["attempts"], job["last_error"]) == (
            "queued",
            1,
            "RateLimitedError",
        )
        assert job["next_attempt_at"] >= (before + timedelta(seconds=600)).isoformat()
        # Not due yet, so the worker finds nothing to do.
        assert work(db_settings, next_job) is False

    def test_a_job_that_keeps_failing_fails_the_document_after_its_last_attempt(
        self, db_client: TestClient, db_settings: Settings
    ) -> None:
        hook = subscribe(db_client, "document.failed")
        document_id = upload(db_client).json()["id"]

        async def last_attempt(
            _: WorkerContext, sessions: async_sessionmaker[AsyncSession]
        ) -> None:
            await _set(sessions, update(Job).values(max_attempts=1))

        work(db_settings, last_attempt)
        work(db_settings, next_job, ScriptedModel(ModelUnavailableError("down")))
        document = db_client.get(f"/v1/documents/{document_id}").json()
        assert document["status"] == "failed"
        assert document["job"]["status"] == "failed"
        assert [d["event"] for d in deliveries(db_client, hook)] == ["document.failed"]

    def test_a_configuration_problem_fails_at_once_without_retrying(
        self, db_client: TestClient, db_settings: Settings
    ) -> None:
        document_id = upload(db_client).json()["id"]
        no_adapters = ModelGateway(ModelCatalog.from_toml(CATALOG), {})
        work(db_settings, next_job, model_gateway=no_adapters)
        job = db_client.get(f"/v1/documents/{document_id}").json()["job"]
        assert (job["status"], job["attempts"], job["last_error"]) == (
            "failed",
            1,
            "ConfigurationError",
        )

    def test_a_missing_page_image_fails_the_job(
        self, db_client: TestClient, db_settings: Settings
    ) -> None:
        document_id = upload(db_client).json()["id"]
        asyncio.run(LocalFileStore(db_settings.storage_dir).delete(f"uploads/{document_id}.jpg"))
        work(db_settings, next_job)
        assert db_client.get(f"/v1/documents/{document_id}").json()["status"] == "failed"

    def test_a_type_whose_confidence_model_disappeared_fails_the_job(
        self, db_client: TestClient, db_settings: Settings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        document_id = upload(db_client).json()["id"]
        monkeypatch.setattr("fieldwise.jobs.worker.scoring_for", lambda _: None)
        work(db_settings, next_job)
        job = db_client.get(f"/v1/documents/{document_id}").json()["job"]
        assert (job["status"], job["last_error"]) == ("failed", "PermanentError")

    def test_a_claimed_job_is_invisible_to_other_workers_until_its_lease_runs_out(
        self, db_client: TestClient, db_settings: Settings
    ) -> None:
        upload(db_client)

        async def two_workers(_: WorkerContext, sessions: async_sessionmaker[AsyncSession]) -> Any:
            async with sessions() as first, sessions() as second:
                claimed = await queue.claim(first)  # holds the row lock, not committed
                skipped = await queue.claim(second)
                await first.commit()
            async with sessions() as third:
                leased = await queue.claim(third)  # committed and leased: not due
            await _set(sessions, update(Job).values(run_after=queue.now() - timedelta(seconds=1)))
            async with sessions() as fourth:
                again = await queue.claim(fourth)
                await fourth.commit()
            return claimed, skipped, leased, again

        claimed, skipped, leased, again = work(db_settings, two_workers)
        assert claimed is not None
        assert skipped is None
        assert leased is None
        assert again is not None
        assert again.id == claimed.id
        assert again.attempts == 2

    def test_run_once_does_what_is_due_and_reports_how_much(
        self, db_client: TestClient, db_settings: Settings
    ) -> None:
        subscribe(db_client, "document.processed")
        upload(db_client)
        upload(db_client, page(500, 700))
        # Two jobs, then two deliveries of document.processed.

        async def once(context: WorkerContext, _: Any) -> int:
            return await run_once(context)

        assert work(db_settings, once) == 4
        assert work(db_settings, once) == 0


class TestDeliveries:
    def _processed_with_hook(self, client: TestClient, settings: Settings) -> dict[str, Any]:
        hook = subscribe(client, "document.processed")
        upload(client)
        work(settings, next_job)
        return hook

    def test_a_delivery_is_signed_with_the_subscription_secret(
        self, db_client: TestClient, db_settings: Settings
    ) -> None:
        hook = self._processed_with_hook(db_client, db_settings)
        received: list[httpx2.Request] = []

        def receiver(request: httpx2.Request) -> httpx2.Response:
            received.append(request)
            return httpx2.Response(200)

        assert work(db_settings, next_delivery, receiver=receiver) is True
        request = received[0]
        assert str(request.url) == "http://localhost:9000/hook"
        assert verify_signature(
            hook["secret"], request.headers["Fieldwise-Signature"], request.content
        )
        [delivery] = deliveries(db_client, hook)
        assert request.headers["Fieldwise-Delivery"] == delivery["id"]
        assert (delivery["status"], delivery["attempts"], delivery["last_status_code"]) == (
            "delivered",
            1,
            200,
        )
        assert delivery["delivered_at"] is not None
        assert delivery["next_attempt_at"] is None
        assert work(db_settings, next_delivery) is False

    def test_a_failed_delivery_is_retried_later_then_given_up(
        self, db_client: TestClient, db_settings: Settings
    ) -> None:
        hook = self._processed_with_hook(db_client, db_settings)

        def down(_: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(500)

        work(db_settings, next_delivery, receiver=down)
        [delivery] = deliveries(db_client, hook)
        assert (delivery["status"], delivery["attempts"], delivery["last_error"]) == (
            "pending",
            1,
            "HTTP 500",
        )
        assert work(db_settings, next_delivery, receiver=down) is False  # backing off

        async def due_on_last_attempt(
            _: WorkerContext, sessions: async_sessionmaker[AsyncSession]
        ) -> None:
            await _set(
                sessions,
                update(WebhookDelivery).values(
                    attempts=DELIVERY_ATTEMPTS - 1, next_attempt_at=queue.now()
                ),
            )

        work(db_settings, due_on_last_attempt)
        work(db_settings, next_delivery, receiver=down)
        [delivery] = deliveries(db_client, hook)
        assert (delivery["status"], delivery["attempts"]) == ("failed", DELIVERY_ATTEMPTS)


class TestCompletionEvents:
    def test_the_review_that_completes_a_document_announces_it_once(
        self, db_client: TestClient, empty_db: str
    ) -> None:
        hook = subscribe(db_client, "document.completed")
        [document_id] = seed(
            empty_db, processed("Receipt 1", {"total_price": 0.5, "tax_price": 0.6})
        )
        for name in ("total_price", "tax_price"):
            response = db_client.patch(
                f"/v1/documents/{document_id}/fields/{name}",
                json={"action": "confirm"},
                headers={"If-Match": '"1"'},
            )
            assert response.status_code == 200
        [delivery] = deliveries(db_client, hook)
        assert delivery["event"] == "document.completed"

    def test_lowering_the_target_announces_every_document_it_completes(
        self, db_client: TestClient, empty_db: str, db_settings: Settings
    ) -> None:
        hook = subscribe(db_client, "document.completed")
        seed(
            empty_db,
            processed("Receipt 1", {"total_price": 0.93}),
            processed("Receipt 2", {"total_price": 0.10}),
            threshold="0.95",
        )
        assert (
            db_client.put("/v1/policies/receipt", json={"target_accuracy": 0.9}).status_code == 200
        )
        completed = db_client.get("/v1/documents", params={"status": "completed"}).json()["items"]
        events = deliveries(db_client, hook)
        assert len(events) == len(completed) >= 1

        async def payload_ids(_: WorkerContext, sessions: async_sessionmaker[AsyncSession]) -> Any:
            async with sessions() as session:
                rows = await session.scalars(select(WebhookDelivery.payload))
                return {p["data"]["document"]["id"] for p in rows}

        assert work(db_settings, payload_ids) == {d["id"] for d in completed}


class TestWebhookApi:
    def test_the_secret_is_shown_once_and_never_listed(self, db_client: TestClient) -> None:
        created = subscribe(db_client, "document.completed", "document.completed")
        assert created["secret"].startswith("whsec_")
        assert created["events"] == ["document.completed"]
        [listed] = db_client.get("/v1/webhooks").json()
        assert "secret" not in listed
        assert listed["id"] == created["id"]

    def test_a_webhook_can_be_removed_once(self, db_client: TestClient) -> None:
        created = subscribe(db_client, "document.failed")
        assert db_client.delete(f"/v1/webhooks/{created['id']}").status_code == 204
        missing = db_client.delete(f"/v1/webhooks/{created['id']}")
        assert missing.json()["error"]["code"] == "webhook_not_found"
        assert db_client.get(f"/v1/webhooks/{uuid.uuid4()}/deliveries").status_code == 404

    def test_unknown_events_are_refused(self, db_client: TestClient) -> None:
        response = db_client.post(
            "/v1/webhooks", json={"url": "http://localhost/x", "events": ["document.deleted"]}
        )
        assert response.status_code == 422

    def test_deployed_environments_refuse_plain_http(
        self, client_with: Callable[..., TestClient]
    ) -> None:
        client = client_with(env="production")
        response = client.post(
            "/v1/webhooks",
            json={"url": "http://hooks.example.com/x", "events": ["document.failed"]},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_webhook_url"


class TestCatalog:
    def test_document_types_list_their_fields_and_availability(self, db_client: TestClient) -> None:
        types = {t["name"]: t for t in db_client.get("/v1/document-types").json()}
        assert set(types) == {"receipt", "commercial_invoice"}
        assert all(t["available"] for t in types.values())
        receipt_fields = {f["name"]: f for f in types["receipt"]["fields"]}
        assert receipt_fields["total_price"] == {
            "name": "total_price",
            "label": "Total",
            "kind": "amount",
        }

    def test_the_leaderboard_serves_the_committed_comparison(self, db_client: TestClient) -> None:
        board = db_client.get("/v1/leaderboard").json()
        statuses = {r["status"] for d in board["datasets"] for r in d["rows"]}
        assert statuses == {"measured", "not_run"}
