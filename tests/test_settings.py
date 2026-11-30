from pathlib import Path

import pytest

from devicedesk.web import Environment, Settings, SettingsError, parse_settings

SIGNING_SETTING = "DEVICEDESK_SESSION_SECRET"
TEST_LOGIN_SETTING = "DEVICEDESK_TEST_LOGIN"
STRONG_VALUE = "s" * 40
DEVELOPMENT_KEY_MARKER = "development"


def production(extra: dict[str, str] | None = None) -> dict[str, str]:
    base = {"DEVICEDESK_ENV": "production", SIGNING_SETTING: STRONG_VALUE}
    return {**base, **(extra or {})}


def development(extra: dict[str, str] | None = None) -> dict[str, str]:
    return {"DEVICEDESK_ENV": "development", **(extra or {})}


def build_settings(environment: Environment, secret: str, test_login: bool) -> Settings:
    return Settings(
        environment=environment,
        session_secret=secret,
        test_login_enabled=test_login,
        admin_emails=(),
        database_path=Path("x.sqlite3"),
        layout_path=None,
        host="127.0.0.1",
        port=8000,
    )


def test_production_with_a_strong_secret_starts() -> None:
    settings = parse_settings(production())
    assert settings.environment is Environment.PRODUCTION
    assert settings.session_secret == STRONG_VALUE
    assert settings.test_login_enabled is False


def test_environment_defaults_to_production() -> None:
    with pytest.raises(SettingsError, match=SIGNING_SETTING):
        parse_settings({})


def test_unknown_environment_is_refused() -> None:
    with pytest.raises(SettingsError, match="DEVICEDESK_ENV"):
        parse_settings({"DEVICEDESK_ENV": "staging"})


def test_production_refuses_a_missing_secret() -> None:
    with pytest.raises(SettingsError, match=SIGNING_SETTING):
        parse_settings({"DEVICEDESK_ENV": "production"})


def test_production_refuses_an_empty_secret() -> None:
    with pytest.raises(SettingsError, match=SIGNING_SETTING):
        parse_settings(production({SIGNING_SETTING: ""}))


def test_production_refuses_a_whitespace_only_secret() -> None:
    with pytest.raises(SettingsError, match=SIGNING_SETTING):
        parse_settings(production({SIGNING_SETTING: " " * 40}))


def test_production_refuses_a_short_secret() -> None:
    with pytest.raises(SettingsError, match="at least 32"):
        parse_settings(production({SIGNING_SETTING: "short"}))


def test_production_never_falls_back_to_the_development_key() -> None:
    development_key = parse_settings(development()).session_secret
    with pytest.raises(SettingsError):
        parse_settings(production({SIGNING_SETTING: development_key}))


def test_production_refuses_test_login_when_enabled() -> None:
    with pytest.raises(SettingsError, match=TEST_LOGIN_SETTING):
        parse_settings(production({TEST_LOGIN_SETTING: "1"}))


def test_production_refuses_the_test_login_setting_even_when_switched_off() -> None:
    with pytest.raises(SettingsError, match=TEST_LOGIN_SETTING):
        parse_settings(production({TEST_LOGIN_SETTING: "0"}))


def test_production_refuses_an_empty_test_login_setting() -> None:
    with pytest.raises(SettingsError, match=TEST_LOGIN_SETTING):
        parse_settings(production({TEST_LOGIN_SETTING: ""}))


def test_settings_cannot_be_built_for_production_with_test_login() -> None:
    with pytest.raises(SettingsError, match="test login"):
        build_settings(Environment.PRODUCTION, STRONG_VALUE, test_login=True)


def test_settings_cannot_be_built_for_production_with_an_empty_secret() -> None:
    with pytest.raises(SettingsError, match=SIGNING_SETTING):
        build_settings(Environment.PRODUCTION, "", test_login=False)


def test_development_without_a_secret_uses_the_development_key() -> None:
    settings = parse_settings(development())
    assert settings.environment is Environment.DEVELOPMENT
    assert DEVELOPMENT_KEY_MARKER in settings.session_secret


def test_development_with_an_empty_secret_uses_the_development_key() -> None:
    settings = parse_settings(development({SIGNING_SETTING: "  "}))
    assert DEVELOPMENT_KEY_MARKER in settings.session_secret


def test_development_keeps_a_secret_it_is_given() -> None:
    given = "a-secret-chosen-by-the-developer"
    settings = parse_settings(development({SIGNING_SETTING: given}))
    assert settings.session_secret == given


def test_test_login_is_off_in_development_unless_asked_for() -> None:
    assert parse_settings(development()).test_login_enabled is False
    assert parse_settings(development({TEST_LOGIN_SETTING: "0"})).test_login_enabled is False


def test_test_login_is_on_in_development_when_asked_for() -> None:
    assert parse_settings(development({TEST_LOGIN_SETTING: "1"})).test_login_enabled is True


def test_test_login_setting_must_be_zero_or_one() -> None:
    with pytest.raises(SettingsError, match=TEST_LOGIN_SETTING):
        parse_settings(development({TEST_LOGIN_SETTING: "yes"}))


def test_admin_list_is_split_trimmed_and_lowercased() -> None:
    settings = parse_settings(
        development({"DEVICEDESK_ADMIN_EMAILS": " Boss@Example.com , b@x.io ,"})
    )
    assert settings.admin_emails == ("boss@example.com", "b@x.io")


def test_development_has_a_default_admin_so_test_login_as_admin_works() -> None:
    assert len(parse_settings(development()).admin_emails) == 1


def test_production_has_no_default_admin() -> None:
    assert parse_settings(production()).admin_emails == ()


def test_database_host_and_port_come_from_settings() -> None:
    settings = parse_settings(
        development(
            {
                "DEVICEDESK_DATABASE": "/data/dd.sqlite3",
                "DEVICEDESK_HOST": "192.0.2.10",
                "DEVICEDESK_PORT": "9000",
            }
        )
    )
    assert settings.database_path == Path("/data/dd.sqlite3")
    assert settings.host == "192.0.2.10"
    assert settings.port == 9000


def test_port_must_be_a_number() -> None:
    with pytest.raises(SettingsError, match="DEVICEDESK_PORT"):
        parse_settings(development({"DEVICEDESK_PORT": "eighty"}))
