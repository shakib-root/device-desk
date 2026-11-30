import os
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from devicedesk.ops import CheckResult

DEVELOPMENT_SESSION_KEY = "development-only-session-key-not-a-secret"
DEVELOPMENT_ADMIN_EMAIL = "admin@devicedesk.test"
MINIMUM_SECRET_LENGTH = 32
DEFAULT_DATABASE = "devicedesk.sqlite3"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

ENVIRONMENT_KEY = "DEVICEDESK_ENV"
SIGNING_SETTING = "DEVICEDESK_SESSION_SECRET"
TEST_LOGIN_KEY = "DEVICEDESK_TEST_LOGIN"
ADMINS_KEY = "DEVICEDESK_ADMIN_EMAILS"
DATABASE_KEY = "DEVICEDESK_DATABASE"
LAYOUT_KEY = "DEVICEDESK_LAYOUT"
HOST_KEY = "DEVICEDESK_HOST"
PORT_KEY = "DEVICEDESK_PORT"
GIT_SHA_KEY = "GIT_SHA"
UNKNOWN_GIT_SHA = "unknown"


class SettingsError(ValueError):
    pass


class Environment(StrEnum):
    DEVELOPMENT = "development"
    PRODUCTION = "production"


@dataclass(frozen=True, slots=True)
class Settings:
    environment: Environment
    session_secret: str
    test_login_enabled: bool
    admin_emails: tuple[str, ...]
    database_path: Path
    layout_path: Path | None
    host: str
    port: int
    git_sha: str = UNKNOWN_GIT_SHA

    def __post_init__(self) -> None:
        if self.environment is Environment.PRODUCTION:
            if self.test_login_enabled:
                raise SettingsError(
                    "Production can't run with test login on. Remove the "
                    f"{TEST_LOGIN_KEY} setting from the production environment."
                )
            _require_strong_secret(self.session_secret)


def auth_config_check(settings: Settings) -> CheckResult:
    if settings.environment is Environment.DEVELOPMENT:
        return CheckResult(True, "Development: the fixed session secret is allowed")
    if settings.test_login_enabled:
        return CheckResult(False, "Test login is on in production")
    if (
        len(settings.session_secret.strip()) < MINIMUM_SECRET_LENGTH
        or settings.session_secret == DEVELOPMENT_SESSION_KEY
    ):
        return CheckResult(False, "The session secret is missing, short or the development key")
    return CheckResult(True, "Session secret is set and test login is off")


def parse_settings(environ: Mapping[str, str]) -> Settings:
    environment = _environment(environ)
    return Settings(
        environment=environment,
        session_secret=_session_secret(environ, environment),
        test_login_enabled=_test_login_enabled(environ, environment),
        admin_emails=_admin_emails(environ, environment),
        database_path=Path(environ.get(DATABASE_KEY, DEFAULT_DATABASE)),
        layout_path=Path(environ[LAYOUT_KEY]) if LAYOUT_KEY in environ else None,
        host=environ.get(HOST_KEY, DEFAULT_HOST),
        port=_port(environ),
        git_sha=environ.get(GIT_SHA_KEY, "").strip() or UNKNOWN_GIT_SHA,
    )


def settings_from_environment() -> Settings:
    return parse_settings(os.environ)


def _environment(environ: Mapping[str, str]) -> Environment:
    value = environ.get(ENVIRONMENT_KEY, Environment.PRODUCTION.value)
    try:
        return Environment(value)
    except ValueError:
        raise SettingsError(
            f"{ENVIRONMENT_KEY} is '{value}'. Set it to 'development' or 'production'."
        ) from None


def _session_secret(environ: Mapping[str, str], environment: Environment) -> str:
    secret = environ.get(SIGNING_SETTING, "")
    if secret.strip():
        return secret
    if environment is Environment.DEVELOPMENT:
        return DEVELOPMENT_SESSION_KEY
    raise SettingsError(_weak_secret_message())


def _require_strong_secret(secret: str) -> None:
    if not secret.strip() or len(secret.strip()) < MINIMUM_SECRET_LENGTH:
        raise SettingsError(_weak_secret_message())
    if secret == DEVELOPMENT_SESSION_KEY:
        raise SettingsError(_weak_secret_message())


def _weak_secret_message() -> str:
    return (
        f"{SIGNING_SETTING} must be set to a random secret of at least {MINIMUM_SECRET_LENGTH} "
        "characters in production. Generate one with: python -c 'import secrets; "
        "print(secrets.token_urlsafe(48))'."
    )


def _test_login_enabled(environ: Mapping[str, str], environment: Environment) -> bool:
    if environment is Environment.PRODUCTION:
        if TEST_LOGIN_KEY in environ:
            raise SettingsError(
                f"{TEST_LOGIN_KEY} is set, and production refuses to start with it present, "
                "whatever its value. Remove it from the production environment."
            )
        return False
    value = environ.get(TEST_LOGIN_KEY, "0")
    if value not in {"0", "1"}:
        raise SettingsError(f"{TEST_LOGIN_KEY} is '{value}'. Set it to 1 to turn test login on.")
    return value == "1"


def _admin_emails(environ: Mapping[str, str], environment: Environment) -> tuple[str, ...]:
    listed = tuple(
        email.strip().lower() for email in environ.get(ADMINS_KEY, "").split(",") if email.strip()
    )
    if listed or environment is Environment.PRODUCTION:
        return listed
    return (DEVELOPMENT_ADMIN_EMAIL,)


def _port(environ: Mapping[str, str]) -> int:
    value = environ.get(PORT_KEY, str(DEFAULT_PORT))
    try:
        return int(value)
    except ValueError:
        raise SettingsError(f"{PORT_KEY} is '{value}'. Set it to a port number.") from None
