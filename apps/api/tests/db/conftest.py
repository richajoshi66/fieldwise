"""Fixtures for tests that need PostgreSQL.

They run against ``FIELDWISE_TEST_DATABASE_URL`` (locally the ``fieldwise_test``
database of ``scripts/dev_db.py``; in CI a service container). The schema is
built once per session with the real Alembic migrations, and every table is
emptied before each test. Without the variable these tests are skipped.
"""

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from fieldwise.core.settings import Settings
from fieldwise.main import create_app
from tests.db.factories import alembic_config


@pytest.fixture(scope="session")
def database_url() -> str:
    url = Settings(_env_file=None).test_database_url
    if url is None:
        pytest.skip("FIELDWISE_TEST_DATABASE_URL is not set")
    return url.get_secret_value()


@pytest.fixture(scope="session")
def migrated(database_url: str) -> str:
    command.upgrade(alembic_config(database_url), "head")
    return database_url


async def _empty(url: str) -> None:
    engine = create_async_engine(url, poolclass=NullPool)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "TRUNCATE page_images, webhook_deliveries, webhooks, jobs, reviews, fields, "
                "documents, policies CASCADE"
            )
        )
    await engine.dispose()


@pytest.fixture
def empty_db(migrated: str) -> str:
    asyncio.run(_empty(migrated))
    return migrated


@pytest.fixture
async def session(empty_db: str) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(empty_db, poolclass=NullPool)
    async with AsyncSession(engine, expire_on_commit=False) as db_session:
        yield db_session
    await engine.dispose()


@pytest.fixture
def db_settings(empty_db: str, tmp_path: Path) -> Settings:
    return Settings(
        env="test", _env_file=None, database_url=empty_db, storage_dir=tmp_path / "files"
    )


@pytest.fixture
def db_client(db_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(db_settings)) as test_client:
        yield test_client
