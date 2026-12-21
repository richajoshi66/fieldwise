"""A job queue in PostgreSQL.

Workers claim due jobs with ``SELECT ... FOR UPDATE SKIP LOCKED``: concurrent
workers skip rows another worker holds instead of waiting for them, so each job
goes to exactly one worker without a separate broker. A claim is a lease: the
job becomes ``running`` and ``run_after`` moves forward by ``LEASE``. If the
worker crashes, the lease runs out and the job is claimed again.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fieldwise.store.tables import Job

LEASE = timedelta(minutes=10)
MAX_ATTEMPTS = 5
BASE_DELAY = timedelta(seconds=30)
MAX_DELAY = timedelta(hours=1)


def now() -> datetime:
    return datetime.now(UTC)


def backoff(attempts: int, base: timedelta = BASE_DELAY, cap: timedelta = MAX_DELAY) -> timedelta:
    """Exponential: base, 2x base, 4x base ... capped. ``attempts`` counts from 1."""
    return min(cap, base * 2 ** max(0, attempts - 1))


def enqueue(session: AsyncSession, document_id: uuid.UUID) -> Job:
    job = Job(
        id=uuid.uuid4(),
        kind="process_document",
        document_id=document_id,
        status="queued",
        attempts=0,
        max_attempts=MAX_ATTEMPTS,
        run_after=now(),
    )
    session.add(job)
    return job


async def claim(session: AsyncSession) -> Job | None:
    """Take the next due job and lease it. The caller commits."""
    job = await session.scalar(
        select(Job)
        .where(Job.status.in_(("queued", "running")), Job.run_after <= now())
        .order_by(Job.run_after)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = "running"
    job.attempts += 1
    job.run_after = now() + LEASE
    return job


def succeed(job: Job) -> None:
    job.status = "succeeded"
    job.last_error = None


def retry_or_fail(job: Job, error: str, delay: timedelta | None = None) -> bool:
    """Schedule another attempt, or fail the job after its last one. True if it failed."""
    job.last_error = error
    if job.attempts >= job.max_attempts:
        job.status = "failed"
        return True
    job.status = "queued"
    job.run_after = now() + max(delay or timedelta(0), backoff(job.attempts))
    return False


def fail(job: Job, error: str) -> None:
    """Give up now: retrying cannot help (a configuration problem, a missing model)."""
    job.status = "failed"
    job.last_error = error
