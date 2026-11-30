import datetime as dt
import json
import logging
import sqlite3
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from devicedesk.booking import Clock
from devicedesk.ops import (
    REQUEST_ID_HEADER,
    JsonFormatter,
    RequestContextMiddleware,
    configure_logging,
    migrate,
    migration_head,
    migration_status,
)
from devicedesk.web import Settings, create_app, parse_settings

NOW = dt.datetime(2026, 11, 29, 10, 0, tzinfo=dt.timezone(dt.timedelta(hours=6)))
STRONG_SECRET = "p" * 40
SHA = "0123456789abcdef0123456789abcdef01234567"


def fixed(instant: dt.datetime) -> Clock:
    return lambda: instant


def settings_in(tmp_path: Path, environment: str = "development", **extra: str) -> Settings:
    base = {
        "DEVICEDESK_ENV": environment,
        "DEVICEDESK_DATABASE": str(tmp_path / "devicedesk.sqlite3"),
        "GIT_SHA": SHA,
    }
    if environment == "production":
        base["DEVICEDESK_SESSION_SECRET"] = STRONG_SECRET
    return parse_settings({**base, **extra})


def client_for(settings: Settings) -> TestClient:
    return TestClient(create_app(settings, fixed(NOW)), follow_redirects=False)


def test_migrate_creates_the_schema_and_is_idempotent(tmp_path: Path) -> None:
    database = tmp_path / "devicedesk.sqlite3"
    migrate(database)
    migrate(database)
    status = migration_status(database)
    assert status.up_to_date
    assert status.current == migration_head()


def test_migration_status_of_an_unmigrated_database_is_behind(tmp_path: Path) -> None:
    database = tmp_path / "devicedesk.sqlite3"
    sqlite3.connect(database).close()
    status = migration_status(database)
    assert status.current is None
    assert not status.up_to_date


def test_healthz_reports_liveness_without_sign_in(tmp_path: Path) -> None:
    response = client_for(settings_in(tmp_path)).get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "git_sha": SHA}


def test_readyz_reports_every_check_when_all_pass(tmp_path: Path) -> None:
    settings = settings_in(tmp_path)
    migrate(settings.database_path)
    response = client_for(settings).get("/readyz")
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "ok"
    assert set(body["checks"]) == {"database", "migrations", "auth"}
    assert all(check["ok"] for check in body["checks"].values())


def test_readyz_fails_while_migrations_are_pending(tmp_path: Path) -> None:
    response = client_for(settings_in(tmp_path)).get("/readyz")
    body = response.json()
    assert response.status_code == 503
    assert body["status"] == "failing"
    assert body["checks"]["database"]["ok"] is True
    assert body["checks"]["migrations"]["ok"] is False
    assert "expects" in body["checks"]["migrations"]["detail"]


def test_readyz_fails_when_the_database_cannot_be_opened(tmp_path: Path) -> None:
    settings = settings_in(tmp_path)
    migrate(settings.database_path)
    client = client_for(settings)
    settings.database_path.unlink()
    for sidecar in tmp_path.glob("devicedesk.sqlite3-*"):
        sidecar.unlink()
    body = client.get("/readyz").json()
    assert body["checks"]["database"]["ok"] is False
    assert body["checks"]["migrations"]["ok"] is False


def test_readyz_names_the_auth_configuration_in_production(tmp_path: Path) -> None:
    settings = settings_in(tmp_path, "production")
    migrate(settings.database_path)
    body = client_for(settings).get("/readyz").json()
    assert body["checks"]["auth"]["ok"] is True
    assert "session secret" in body["checks"]["auth"]["detail"].lower()


def test_ops_routes_are_not_behind_sign_in(tmp_path: Path) -> None:
    client = client_for(settings_in(tmp_path))
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code in {200, 503}


def test_every_response_carries_a_request_id(tmp_path: Path) -> None:
    client = client_for(settings_in(tmp_path))
    first = client.get("/healthz").headers[REQUEST_ID_HEADER]
    second = client.get("/healthz").headers[REQUEST_ID_HEADER]
    assert first
    assert first != second


def test_a_supplied_request_id_is_kept(tmp_path: Path) -> None:
    client = client_for(settings_in(tmp_path))
    response = client.get("/healthz", headers={REQUEST_ID_HEADER: "from-the-caller-1"})
    assert response.headers[REQUEST_ID_HEADER] == "from-the-caller-1"


def exploding_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)

    @app.get("/boom/{item}")
    def boom(item: str) -> None:
        raise RuntimeError(f"bad {item}")

    return app


def test_an_unhandled_exception_is_logged_with_route_request_id_and_sha(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(SHA)
    client = TestClient(exploding_app(), raise_server_exceptions=False)
    response = client.get("/boom/seven", headers={REQUEST_ID_HEADER: "trace-me"})
    assert response.status_code == 500
    assert response.headers[REQUEST_ID_HEADER] == "trace-me"
    entries = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]
    failures = [entry for entry in entries if entry["message"] == "Unhandled exception"]
    assert len(failures) == 1
    failure = failures[0]
    assert failure["route"] == "/boom/{item}"
    assert failure["request_id"] == "trace-me"
    assert failure["git_sha"] == SHA
    assert failure["level"] == "ERROR"
    assert failure["exception_type"] == "RuntimeError"
    assert "bad seven" in failure["exception"]


def test_json_formatter_emits_one_json_object_per_record() -> None:
    record = logging.LogRecord(
        "devicedesk.test", logging.INFO, __file__, 1, "hello %s", ("you",), None
    )
    entry = json.loads(JsonFormatter(SHA).format(record))
    assert entry["message"] == "hello you"
    assert entry["logger"] == "devicedesk.test"
    assert entry["git_sha"] == SHA
    assert entry["level"] == "INFO"
    assert dt.datetime.fromisoformat(entry["time"]).tzinfo is not None
