"""Events for webhook subscribers, written to an outbox in the caller's transaction.

An event row commits or rolls back with the change it describes, so a subscriber
never hears about a change that did not happen, and a change is never lost
because a send failed. A worker delivers the rows afterwards
(``fieldwise.jobs.deliveries``).

Events:
    document.processed  an uploaded document was read; its fields are decided
    document.completed  every field of a document is accepted, confirmed or corrected
    document.failed     processing gave up after its last attempt
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fieldwise.store.tables import Document, Webhook, WebhookDelivery


def document_payload(document: Document) -> dict[str, Any]:
    """What a subscriber learns about a document: identifiers and state, never values."""
    return {
        "id": str(document.id),
        "reference": document.reference,
        "document_type": document.document_type,
        "status": document.status,
        "url": f"/v1/documents/{document.id}",
    }


async def emit(session: AsyncSession, event: str, document: Document) -> int:
    """Queue ``event`` for every subscriber to it. Returns how many deliveries were queued."""
    hooks = (
        await session.scalars(select(Webhook.id).where(Webhook.events.contains([event])))
    ).all()
    body = {
        "type": event,
        "created_at": datetime.now(UTC).isoformat(),
        "data": {"document": document_payload(document)},
    }
    for webhook_id in hooks:
        session.add(
            WebhookDelivery(id=uuid.uuid4(), webhook_id=webhook_id, event=event, payload=body)
        )
    return len(hooks)
