from pathlib import Path

import pytest

from devicedesk.web import Settings, SettingsError


def test_development_with_test_login_is_allowed() -> None:
    settings = Settings.from_mapping(
        {"DEVICEDESK_ENV": "development", "DEVICEDESK_TEST_LOGIN": "1"}
    )

    assert settings.test_login_enabled
    assert settings.environment == "development"


def test_test_login_is_off_unless_asked_for() -> None:
    settings = Settings.from_mapping({"DEVICEDESK_ENV": "development"})

    assert not settings.test_login_enabled


@pytest.mark.parametrize("environment", [{"DEVICEDESK_ENV": "production"}, {}])
@pytest.mark.parametrize("value", ["1", "true", "0", ""])
def test_production_settings_refuse_to_start_when_test_login_is_present(
    environment: dict[str, str], value: str
) -> None:
    values = {
        **environment,
        "DEVICEDESK_SESSION_SECRET": "a-long-random-secret",
        "DEVICEDESK_TEST_LOGIN": value,
    }

    with pytest.raises(SettingsError) as refusal:
        Settings.from_mapping(values)

    assert "DEVICEDESK_TEST_LOGIN" in str(refusal.value)
    assert "Remove" in str(refusal.value)


def test_production_requires_a_session_secret() -> None:
    with pytest.raises(SettingsError) as refusal:
        Settings.from_mapping({"DEVICEDESK_ENV": "production"})

    assert "DEVICEDESK_SESSION_SECRET" in str(refusal.value)


def test_unknown_environment_is_refused() -> None:
    with pytest.raises(SettingsError) as refusal:
        Settings.from_mapping({"DEVICEDESK_ENV": "staging"})

    assert "DEVICEDESK_ENV" in str(refusal.value)


def test_test_login_value_must_be_a_clear_yes() -> None:
    with pytest.raises(SettingsError):
        Settings.from_mapping({"DEVICEDESK_ENV": "development", "DEVICEDESK_TEST_LOGIN": "maybe"})


def test_admin_list_is_split_and_lowercased() -> None:
    settings = Settings.from_mapping(
        {
            "DEVICEDESK_ENV": "development",
            "DEVICEDESK_ADMIN_EMAILS": "Boss@Example.test, second@example.test ,",
        }
    )

    assert settings.admin_emails == frozenset({"boss@example.test", "second@example.test"})


def test_development_gets_a_default_admin_and_database_path() -> None:
    settings = Settings.from_mapping({"DEVICEDESK_ENV": "development"})

    assert settings.admin_emails == frozenset({"admin@example.test"})
    assert settings.database_path == Path("data/devicedesk.sqlite3")
