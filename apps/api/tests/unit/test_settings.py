import pytest
from pydantic import ValidationError

from fieldwise.core.settings import Settings, get_settings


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
