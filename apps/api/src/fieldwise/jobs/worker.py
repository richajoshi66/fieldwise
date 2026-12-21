"""The worker: process uploaded documents, then deliver webhook events.

Each step is short and commits on its own. The slow part, reading the page with
the model, runs between two transactions, so no row is locked while a model
call is in flight and a crash part-way leaves a job whose lease simply expires.

Run it as its own process (``python -m fieldwise.jobs``), or inside the API with
``FIELDWISE_WORKER_ENABLED=true``. Both are safe to run many times over.
"""

import asyncio
import contextlib
import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fieldwise.ai.gateway import ModelGateway
from fieldwise.ai.port import ConfigurationError, RateLimitedError
from fieldwise.integrations.webhooks import WebhookSender
from fieldwise.jobs import queue
from fieldwise.pipeline.document_types import DEFAULT_TARGET, scoring_for
from fieldwise.pipeline.ocr import OcrEngine
from fieldwise.pipeline.process import Reading, read_document
from fieldwise.store.events import emit
from fieldwise.store.files import FileStore
from fieldwise.store.tables import Document, Job, Webhook, WebhookDelivery
from fieldwise.store.workflow import ensure_policy, rounded, store_assessment

logger = logging.getLogger(__name__)

DELIVERY_ATTEMPTS = 8
DELIVERY_BASE = timedelta(seconds=30)
DELIVERY_CAP = timedelta(hours=6)
DELIVERY_LEASE = timedelta(minutes=2)


@dataclass(frozen=True)
class WorkerContext:
    sessionmaker: async_sessionmaker[AsyncSession]
    files: FileStore
    gateway: ModelGateway
    ocr: OcrEngine
    sender: WebhookSender


class PermanentError(Exception):
    """Retrying cannot help: the job fails now."""


async def _mark_failed(session: AsyncSession, job: Job) -> None:
    document = await session.get_one(Document, job.document_id)
    document.status = "failed"
    await session.flush()
    await emit(session, "document.failed", document)


async def _read(context: WorkerContext, job_id: uuid.UUID) -> tuple[Reading, float]:
    async with context.sessionmaker() as session:
        job = await session.get_one(Job, job_id)
        document = await session.get_one(Document, job.document_id)
        document.status = "processing"
        document_type, image_key = document.document_type, document.image_key
        await session.commit()
    scoring = scoring_for(document_type)
    if scoring is None:
        raise PermanentError(f"no confidence model for {document_type}")
    image = await context.files.get(image_key)
    if image is None:
        raise PermanentError("page image missing from storage")
    reading = await read_document(context.gateway, context.ocr, document_type, image, scoring.model)
    threshold = scoring.curve.threshold_for(DEFAULT_TARGET)
    if threshold is None:  # pragma: no cover - the committed curves all reach the default
        raise PermanentError("default accuracy target is not reachable")
    return reading, threshold


async def _store(
    context: WorkerContext, job_id: uuid.UUID, reading: Reading, threshold: float
) -> None:
    async with context.sessionmaker() as session:
        job = await session.get_one(Job, job_id)
        document = await session.get_one(Document, job.document_id)
        version = document.confidence_model
        policy = await ensure_policy(
            session, document.document_type, version, Decimal(str(DEFAULT_TARGET)),
            rounded(threshold),
        )  # fmt: skip
        document.model = reading.model
        await store_assessment(
            session, document, reading.assessment, reading.confidences, policy.threshold,
            reading.items,
        )  # fmt: skip
        await emit(session, "document.processed", document)
        if document.status == "completed":
            await emit(session, "document.completed", document)
        queue.succeed(job)
        await session.commit()


async def _settle_failure(context: WorkerContext, job_id: uuid.UUID, error: Exception) -> None:
    async with context.sessionmaker() as session:
        job = await session.get_one(Job, job_id)
        message = f"{type(error).__name__}: {error}"[:500]
        if isinstance(error, PermanentError | ConfigurationError):
            queue.fail(job, message)
            failed = True
        else:
            delay = (
                timedelta(seconds=error.retry_after_seconds or 0)
                if isinstance(error, RateLimitedError)
                else None
            )
            failed = queue.retry_or_fail(job, message, delay)
        if failed:
            await _mark_failed(session, job)
        else:
            document = await session.get_one(Document, job.document_id)
            document.status = "received"
        await session.commit()
    logger.warning(
        "job_attempt_failed",
        extra={"job_id": str(job_id), "error": type(error).__name__, "gave_up": failed},
    )


async def process_next_job(context: WorkerContext) -> bool:
    """Claim and run one due job. False when none was due."""
    async with context.sessionmaker() as session:
        job = await queue.claim(session)
        if job is None:
            return False
        job_id = job.id
        await session.commit()
    try:
        reading, threshold = await _read(context, job_id)
        await _store(context, job_id, reading, threshold)
    except Exception as error:  # every failure is recorded on the job, then retried or failed
        await _settle_failure(context, job_id, error)
    else:
        logger.info("job_succeeded", extra={"job_id": str(job_id)})
    return True


def delivery_backoff(attempts: int) -> timedelta:
    return queue.backoff(attempts, DELIVERY_BASE, DELIVERY_CAP)


async def deliver_next(context: WorkerContext) -> bool:
    """Claim and send one due webhook delivery. False when none was due."""
    async with context.sessionmaker() as session:
        delivery = await session.scalar(
            select(WebhookDelivery)
            .where(
                WebhookDelivery.status == "pending", WebhookDelivery.next_attempt_at <= queue.now()
            )
            .order_by(WebhookDelivery.next_attempt_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if delivery is None:
            return False
        webhook = await session.get_one(Webhook, delivery.webhook_id)
        delivery.attempts += 1
        delivery.next_attempt_at = queue.now() + DELIVERY_LEASE
        target = (webhook.url, webhook.secret, delivery.event, str(delivery.id), delivery.payload)
        delivery_id = delivery.id
        await session.commit()
    outcome = await context.sender.send(*target)
    async with context.sessionmaker() as session:
        delivery = await session.get_one(WebhookDelivery, delivery_id)
        delivery.last_status_code = outcome.status_code
        delivery.last_error = outcome.error
        if outcome.delivered:
            delivery.status = "delivered"
            delivery.delivered_at = queue.now()
        elif delivery.attempts >= DELIVERY_ATTEMPTS:
            delivery.status = "failed"
        else:
            delivery.next_attempt_at = queue.now() + delivery_backoff(delivery.attempts)
        await session.commit()
    return True


async def run_once(context: WorkerContext, batch: int = 10) -> int:
    """Do up to ``batch`` jobs and ``batch`` deliveries that are due. Returns how many."""
    done = 0
    for _ in range(batch):
        if not await process_next_job(context):
            break
        done += 1
    for _ in range(batch):
        if not await deliver_next(context):
            break
        done += 1
    return done


async def run_forever(context: WorkerContext, poll_seconds: float, stop: asyncio.Event) -> None:
    """Work until ``stop`` is set, sleeping ``poll_seconds`` whenever nothing is due."""
    while not stop.is_set():
        try:
            busy = await run_once(context)
        except Exception:  # keep the loop alive; the next poll retries
            logger.exception("worker_iteration_failed")
            busy = 0
        if not busy:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
