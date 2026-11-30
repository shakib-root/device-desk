import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self

ENVIRONMENT = "DEVICEDESK_ENV"
TEST_LOGIN = "DEVICEDESK_TEST_LOGIN"
ADMIN_EMAILS = "DEVICEDESK_ADMIN_EMAILS"
DATABASE = "DEVICEDESK_DATABASE"
SESSION_KEY_SETTING = "DEVICEDESK_SESSION_SECRET"
HOST = "DEVICEDESK_HOST"
PORT = "DEVICEDESK_PORT"

DEVELOPMENT_SESSION_KEY = "development-only-session-key"
DEVELOPMENT_ADMIN_EMAIL = "admin@example.test"
YES = frozenset({"1", "true", "yes", "on"})
NO = frozenset({"0", "false", "no", "off", ""})

type Environment = Literal["development", "production"]


class SettingsError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    environment: Environment
    test_login_enabled: bool
    admin_emails: frozenset[str]
    database_path: Path
    session_secret: str
    host: str
    port: int

    @classmethod
    def from_environment(cls) -> Self:
        return cls.from_mapping(os.environ)

    @classmethod
    def from_mapping(cls, values: Mapping[str, str]) -> Self:
        environment = _environment(values)
        production = environment == "production"
        if production and TEST_LOGIN in values:
            raise SettingsError(
                f"{TEST_LOGIN} is set, but test login must never run in production. "
                f"Remove {TEST_LOGIN} from the environment, or set {ENVIRONMENT}=development "
                "on a development machine."
            )
        session_key = values.get(SESSION_KEY_SETTING)
        if session_key is None and production:
            raise SettingsError(
                f"{SESSION_KEY_SETTING} is not set. Production needs a long random secret; "
                "set it as a Fly secret."
            )
        admin_text = values.get(ADMIN_EMAILS)
        if admin_text is None and not production:
            admin_text = DEVELOPMENT_ADMIN_EMAIL
        return cls(
            environment=environment,
            test_login_enabled=_test_login(values),
            admin_emails=_emails(admin_text or ""),
            database_path=Path(values.get(DATABASE, "data/devicedesk.sqlite3")),
            session_secret=session_key or DEVELOPMENT_SESSION_KEY,
            host=values.get(HOST, "127.0.0.1"),
            port=_port(values.get(PORT, "8000")),
        )


def _environment(values: Mapping[str, str]) -> Environment:
    value = values.get(ENVIRONMENT, "production")
    if value == "development":
        return "development"
    if value == "production":
        return "production"
    raise SettingsError(f"{ENVIRONMENT} is {value!r}. Use development or production.")


def _test_login(values: Mapping[str, str]) -> bool:
    value = values.get(TEST_LOGIN, "").strip().lower()
    if value in YES:
        return True
    if value in NO:
        return False
    raise SettingsError(f"{TEST_LOGIN} is {value!r}. Use 1 to turn test login on.")


def _emails(text: str) -> frozenset[str]:
    return frozenset(entry.strip().lower() for entry in text.split(",") if entry.strip())


def _port(text: str) -> int:
    try:
        return int(text)
    except ValueError as error:
        raise SettingsError(f"{PORT} is {text!r}. Use a port number such as 8000.") from error
