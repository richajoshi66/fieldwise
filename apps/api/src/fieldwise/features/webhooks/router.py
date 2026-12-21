"""``/v1/webhooks``: subscribe a URL to document events, list, remove, see deliveries."""

import asyncio
import secrets
import socket
import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from fieldwise.core.auth import Admin
from fieldwise.core.db import Session
from fieldwise.core.errors import AppError
from fieldwise.core.settings import Settings
from fieldwise.features.webhooks.urls import UnsafeUrlError, check_webhook_url
from fieldwise.store.tables import Webhook, WebhookDelivery

router = APIRouter(prefix="/v1/webhooks", tags=["webhooks"])

Event = Literal["document.processed", "document.completed", "document.failed"]


class WebhookNotFoundError(AppError):
    status_code = 404
    code = "webhook_not_found"


class InvalidWebhookUrlError(AppError):
    status_code = 422
    code = "invalid_webhook_url"


class NewWebhook(BaseModel):
    url: str = Field(max_length=2000)
    events: list[Event] = Field(min_length=1)


class WebhookView(BaseModel):
    id: uuid.UUID
    url: str
    events: list[str]
    created_at: datetime


class CreatedWebhook(WebhookView):
    # Shown once. Use it to verify the Fieldwise-Signature header.
    secret: str


class DeliveryView(BaseModel):
    id: uuid.UUID
    event: str
    status: Literal["pending", "delivered", "failed"]
    attempts: int
    last_status_code: int | None
    last_error: str | None
    created_at: datetime
    delivered_at: datetime | None
    next_attempt_at: datetime | None


async def _resolve(host: str, port: int) -> Iterable[str]:  # pragma: no cover - real DNS
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def _view(hook: Webhook) -> WebhookView:
    return WebhookView(id=hook.id, url=hook.url, events=hook.events, created_at=hook.created_at)


@router.post("", status_code=201)
async def create_webhook(
    _: Admin, body: NewWebhook, session: Session, request: Request
) -> CreatedWebhook:
    settings: Settings = request.app.state.settings
    try:
        url = await check_webhook_url(
            body.url, allow_private=settings.env in ("local", "test"), resolve=_resolve
        )
    except UnsafeUrlError as error:
        raise InvalidWebhookUrlError(str(error).capitalize() + ".") from None
    hook = Webhook(
        id=uuid.uuid4(),
        url=url,
        secret=f"whsec_{secrets.token_urlsafe(32)}",
        events=sorted(set(body.events)),
    )
    session.add(hook)
    await session.commit()
    await session.refresh(hook)
    return CreatedWebhook(**_view(hook).model_dump(), secret=hook.secret)


@router.get("")
async def list_webhooks(_: Admin, session: Session) -> list[WebhookView]:
    hooks = await session.scalars(select(Webhook).order_by(Webhook.created_at))
    return [_view(h) for h in hooks]


@router.delete("/{webhook_id}", status_code=204, response_class=Response)
async def delete_webhook(_: Admin, webhook_id: uuid.UUID, session: Session) -> Response:
    hook = await session.get(Webhook, webhook_id)
    if hook is None:
        raise WebhookNotFoundError("No webhook with that id.")
    await session.delete(hook)
    await session.commit()
    return Response(status_code=204)


@router.get("/{webhook_id}/deliveries")
async def list_deliveries(
    _: Admin,
    webhook_id: uuid.UUID,
    session: Session,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[DeliveryView]:
    if await session.get(Webhook, webhook_id) is None:
        raise WebhookNotFoundError("No webhook with that id.")
    deliveries = await session.scalars(
        select(WebhookDelivery)
        .where(WebhookDelivery.webhook_id == webhook_id)
        .order_by(WebhookDelivery.created_at.desc())
        .limit(limit)
    )
    return [
        DeliveryView(
            id=d.id,
            event=d.event,
            status=d.status,
            attempts=d.attempts,
            last_status_code=d.last_status_code,
            last_error=d.last_error,
            created_at=d.created_at,
            delivered_at=d.delivered_at,
            next_attempt_at=d.next_attempt_at if d.status == "pending" else None,
        )
        for d in deliveries
    ]
