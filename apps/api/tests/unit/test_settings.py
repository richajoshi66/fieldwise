import pytest
from pydantic import ValidationError

from fieldwise.core.settings import Settings, asyncpg_url, get_settings


def test_defaults_are_safe_for_local_development() -> None:
    settings = Settings(_env_file=None)

    assert settings.env == "local"
    assert settings.log_level == "INFO"


def test_values_come_from_prefixed_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIELDWISE_ENV", "production")
    monkeypatch.setenv("FIELDWISE_LOG_LEVEL", "WARNING")

    settings = Settings(_env_file=None)

    assert settings.env == "production"
    assert settings.log_level == "WARNING"


def test_a_malformed_value_stops_start_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIELDWISE_ENV", "staging-ish")

    with pytest.raises(ValidationError, match="env"):
        Settings(_env_file=None)


def test_settings_cannot_be_changed_after_start_up() -> None:
    settings = Settings(_env_file=None)

    with pytest.raises(ValidationError, match="frozen"):
        settings.env = "production"  # type: ignore[misc]


def test_get_settings_reads_the_environment_once(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("FIELDWISE_LOG_LEVEL", "ERROR")
    try:
        first = get_settings()
        monkeypatch.setenv("FIELDWISE_LOG_LEVEL", "DEBUG")

        assert get_settings() is first
        assert first.log_level == "ERROR"
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            "postgresql://u:p@ep-x.neon.tech/db?sslmode=require&channel_binding=require",
            "postgresql+asyncpg://u:p@ep-x.neon.tech/db?ssl=require",
        ),
        ("postgres://u@h:5432/db", "postgresql+asyncpg://u@h:5432/db"),
        (
            "postgresql+asyncpg://u@127.0.0.1:54329/fieldwise",
            "postgresql+asyncpg://u@127.0.0.1:54329/fieldwise",
        ),
        (
            "postgresql://u@h/db?sslmode=odd&application_name=x",
            "postgresql+asyncpg://u@h/db?sslmode=odd&application_name=x",
        ),
    ],
)
def test_a_provider_url_is_rewritten_for_the_async_driver(given: str, expected: str) -> None:
    assert asyncpg_url(given) == expected


def test_database_urls_are_normalised_when_settings_load() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgres://u@h/db?sslmode=require",
        test_database_url="postgresql://u@h/test",
    )
    assert settings.database_url is not None
    assert settings.database_url.get_secret_value() == "postgresql+asyncpg://u@h/db?ssl=require"
    assert settings.test_database_url is not None
    assert settings.test_database_url.get_secret_value() == "postgresql+asyncpg://u@h/test"
