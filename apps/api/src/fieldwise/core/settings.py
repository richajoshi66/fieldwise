"""Application settings.

This is the only module allowed to read the process environment. The rule is
enforced by ``scripts/check_architecture.py`` (``env-only-in-settings``).

Values are validated when the application starts. A missing or malformed value
stops start-up instead of surfacing later as a confusing runtime error.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "test", "preview", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


_SSLMODES = {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}


def asyncpg_url(url: str) -> str:
    """Accept a PostgreSQL URL as hosting providers print it and return one asyncpg takes.

    Providers hand out ``postgres://`` or ``postgresql://`` URLs with libpq options
    such as ``sslmode=require&channel_binding=require``. The async driver needs its
    own scheme, spells the TLS option ``ssl``, and does not know ``channel_binding``.
    """
    parts = urlsplit(url)
    scheme = parts.scheme
    if scheme in {"postgres", "postgresql"}:
        scheme = "postgresql+asyncpg"
    query = []
    for name, value in parse_qsl(parts.query, keep_blank_values=True):
        if name == "channel_binding":
            continue
        if name == "sslmode" and value in _SSLMODES:
            name = "ssl"
        query.append((name, value))
    return urlunsplit(parts._replace(scheme=scheme, query=urlencode(query)))


class Settings(BaseSettings):
    """Typed configuration, read from ``FIELDWISE_*`` variables and a local ``.env``."""

    model_config = SettingsConfigDict(
        env_prefix="FIELDWISE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    env: Environment = "local"
    log_level: LogLevel = "INFO"

    # Model access. The key is optional so the service and tests run without one;
    # anything that calls a model fails with a clear error when it is missing.
    gemini_api_key: SecretStr | None = None
    model_catalog_path: Path = Path("config/models.toml")

    # Storage. The URL is a secret in deployed environments (it carries a
    # password); locally it points at the cluster from ``scripts/dev_db.py``.
    database_url: SecretStr | None = None
    # A separate, disposable database for the test suite; tests empty it freely.
    test_database_url: SecretStr | None = None
    # Where page images live: a folder, or the database (for hosts without a disk).
    file_store: Literal["local", "database"] = "local"
    storage_dir: Path = Path(".data/pages")

    @field_validator("database_url", "test_database_url", mode="after")
    @classmethod
    def _for_asyncpg(cls, url: SecretStr | None) -> SecretStr | None:
        return None if url is None else SecretStr(asyncpg_url(url.get_secret_value()))

    # Browser origins allowed to call the API (the review workbench in development).
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")

    # Uploads and processing.
    max_upload_bytes: int = 8_000_000
    # "rapidocr" needs the optional ``ocr`` dependency group; "none" processes
    # without word boxes, which lowers confidence and sends more fields to review.
    ocr_engine: Literal["rapidocr", "none"] = "rapidocr"
    # Run the job and webhook worker inside the API process. Off by default so
    # tests and multi-instance deployments decide where work runs.
    worker_enabled: bool = False
    worker_poll_seconds: float = 2.0
    # When set, uploads and webhook management require ``Authorization: Bearer <token>``.
    admin_token: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, read once."""
    return Settings()
