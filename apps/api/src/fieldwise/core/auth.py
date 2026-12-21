"""A shared admin token for the endpoints that cost money or reach out.

Uploading spends model quota and webhooks send requests to other servers, so a
deployment sets ``FIELDWISE_ADMIN_TOKEN`` and those endpoints then require
``Authorization: Bearer <token>``. Locally the token is unset and they are open.
This is a deliberately small guard for a single-tenant demo, not user accounts.
"""

import hmac
from typing import Annotated

from fastapi import Depends, Request

from fieldwise.core.errors import AppError
from fieldwise.core.settings import Settings


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"


def require_admin(request: Request) -> None:
    settings: Settings = request.app.state.settings
    if settings.admin_token is None:
        return
    expected = f"Bearer {settings.admin_token.get_secret_value()}"
    given = request.headers.get("Authorization", "")
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise UnauthorizedError("This endpoint needs the admin token.")


Admin = Annotated[None, Depends(require_admin)]
