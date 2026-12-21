"""Application settings.

This is the only module allowed to read the process environment. The rule is
enforced by ``scripts/check_architecture.py`` (``env-only-in-settings``).

Values are validated when the application starts. A missing or malformed value
stops start-up instead of surfacing later as a confusing runtime error.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "test", "preview", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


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
    storage_dir: Path = Path(".data/pages")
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
