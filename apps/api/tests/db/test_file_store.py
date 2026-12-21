"""Page images kept in PostgreSQL, for hosts without a persistent disk."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from fieldwise.core.settings import Settings
from fieldwise.main import create_app
from fieldwise.store.files import DatabaseFileStore, InvalidKeyError, make_file_store
from tests.db.test_jobs_and_webhooks import upload


async def test_the_database_store_round_trips_overwrites_and_deletes(empty_db: str) -> None:
    engine = create_async_engine(empty_db, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    files = make_file_store(
        Settings(_env_file=None, file_store="database", database_url=empty_db), sessions
    )
    assert isinstance(files, DatabaseFileStore)

    assert await files.get("uploads/a.jpg") is None
    await files.put("uploads/a.jpg", b"first")
    await files.put("uploads/a.jpg", b"second")
    assert await files.get("uploads/a.jpg") == b"second"
    await files.delete("uploads/a.jpg")
    assert await files.get("uploads/a.jpg") is None
    await files.delete("uploads/a.jpg")

    with pytest.raises(InvalidKeyError):
        await files.put("../escape", b"x")
    await engine.dispose()


def test_an_upload_is_served_from_the_database_when_no_disk_is_kept(
    empty_db: str, tmp_path: Path
) -> None:
    settings = Settings(
        env="test",
        _env_file=None,
        database_url=empty_db,
        file_store="database",
        storage_dir=tmp_path / "unused",
    )
    with TestClient(create_app(settings)) as client:
        body = upload(client).json()
        document = client.get(body["url"]).json()
        image = client.get(document["page"]["image_url"])
        assert image.status_code == 200
        assert image.headers["content-type"] == "image/jpeg"
        assert image.content[:2] == b"\xff\xd8"
    assert not (tmp_path / "unused").exists()
