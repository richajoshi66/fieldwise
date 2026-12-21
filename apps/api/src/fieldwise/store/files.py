"""Where page images live.

Two stores behind one async protocol: a folder on local disk (development, and any
host with a persistent volume) and a ``page_images`` table (hosts whose disk is wiped
on every deploy, such as free web-service tiers). Keys are checked the same way for
both, so a key that is valid in one is valid in the other.
"""

import re
from pathlib import Path
from typing import Protocol

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from fieldwise.core.settings import Settings
from fieldwise.store.tables import PageImage

_KEY = re.compile(r"^[a-z0-9][a-z0-9/_.-]*$")


class FileStore(Protocol):
    async def put(self, key: str, data: bytes) -> None: ...

    async def get(self, key: str) -> bytes | None: ...

    async def delete(self, key: str) -> None: ...


class InvalidKeyError(ValueError):
    """A key that could escape the store's root, or is otherwise malformed."""


def _check(key: str) -> str:
    if not _KEY.match(key) or ".." in key or "//" in key:
        raise InvalidKeyError(f"invalid storage key: {key!r}")
    return key


class LocalFileStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    async def put(self, key: str, data: bytes) -> None:
        path = self.root / _check(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    async def get(self, key: str) -> bytes | None:
        path = self.root / _check(key)
        return path.read_bytes() if path.is_file() else None

    async def delete(self, key: str) -> None:
        (self.root / _check(key)).unlink(missing_ok=True)


class DatabaseFileStore:
    """Page images as rows. A page is a ~200 KB JPEG, so a free 1 GB database holds
    a few thousand of them, which is plenty for a demo."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    async def put(self, key: str, data: bytes) -> None:
        statement = (
            insert(PageImage)
            .values(key=_check(key), data=data)
            .on_conflict_do_update(index_elements=["key"], set_={"data": data})
        )
        async with self.sessions() as session:
            await session.execute(statement)
            await session.commit()

    async def get(self, key: str) -> bytes | None:
        async with self.sessions() as session:
            data: bytes | None = await session.scalar(
                select(PageImage.data).where(PageImage.key == _check(key))
            )
            return data

    async def delete(self, key: str) -> None:
        async with self.sessions() as session:
            await session.execute(delete(PageImage).where(PageImage.key == _check(key)))
            await session.commit()


def make_file_store(
    settings: Settings, sessions: async_sessionmaker[AsyncSession] | None = None
) -> FileStore:
    if settings.file_store == "database":
        if sessions is None:
            raise ValueError("the database file store needs a sessionmaker")
        return DatabaseFileStore(sessions)
    return LocalFileStore(settings.storage_dir)
