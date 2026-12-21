"""The migrations build exactly the schema the table classes describe, and undo cleanly."""

import asyncio
from typing import Any

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, inspect
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from fieldwise.core.db import Base
from fieldwise.store import tables  # noqa: F401 - registers the tables on Base
from tests.db.factories import alembic_config


async def _on_connection[T](url: str, work: Any) -> T:
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            result: T = await connection.run_sync(work)
            return result
    finally:
        await engine.dispose()


def _differences(connection: Connection) -> list[Any]:
    return list(compare_metadata(MigrationContext.configure(connection), Base.metadata))


def _tables(connection: Connection) -> set[str]:
    return set(inspect(connection).get_table_names())


def test_migrated_schema_matches_the_table_classes(migrated: str) -> None:
    assert asyncio.run(_on_connection(migrated, _differences)) == []


def test_downgrade_removes_every_table_and_upgrade_restores_them(migrated: str) -> None:
    config = alembic_config(migrated)
    command.downgrade(config, "base")
    try:
        assert asyncio.run(_on_connection(migrated, _tables)) <= {"alembic_version"}
    finally:
        command.upgrade(config, "head")
    expected = {"documents", "fields", "reviews", "policies", "jobs", "webhooks", "page_images"}
    assert expected | {"webhook_deliveries"} <= asyncio.run(_on_connection(migrated, _tables))
