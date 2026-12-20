"""Database engine and sessions.

One async engine per application, created at start-up from settings. Request
handlers receive a session through the ``Session`` dependency. Writes commit
explicitly in the service that makes them, before the response is built;
anything left uncommitted is rolled back when the session closes.
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from fieldwise.core.errors import AppError
from fieldwise.core.settings import Settings


class Base(DeclarativeBase):
    """Base class for every table."""


class DatabaseNotConfiguredError(AppError):
    status_code = 503
    code = "database_not_configured"


def create_engine(settings: Settings) -> AsyncEngine | None:
    if settings.database_url is None:
        return None
    return create_async_engine(settings.database_url.get_secret_value(), pool_pre_ping=True)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def _session(request: Request) -> AsyncIterator[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] | None = request.app.state.sessionmaker
    if factory is None:
        raise DatabaseNotConfiguredError("This deployment has no database configured.")
    async with factory() as session:
        yield session


Session = Annotated[AsyncSession, Depends(_session)]
