from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from devicedesk.web import Settings, SettingsError, create_app, create_app_from_environment

DHAKA = ZoneInfo("Asia/Dhaka")


@dataclass
class FixedClock:
    instant: datetime

    def now(self) -> datetime:
        return self.instant


class Elements(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.found.append({"tag": tag, **{key: value or "" for key, value in attrs}})


def elements(html: str) -> list[dict[str, str]]:
    parser = Elements()
    parser.feed(html)
    return parser.found


def spaces_on(html: str) -> dict[str, str]:
    return {
        found.get("data-desk-id") or found["data-room-id"]: found.get("aria-label", "")
        for found in elements(html)
        if "data-desk-id" in found or "data-room-id" in found
    }


def development_settings(directory: Path, **overrides: str) -> Settings:
    values = {
        "DEVICEDESK_ENV": "development",
        "DEVICEDESK_TEST_LOGIN": "1",
        "DEVICEDESK_DATABASE": str(directory / "devicedesk.sqlite3"),
        "DEVICEDESK_ADMIN_EMAILS": "boss@example.test",
        **overrides,
    }
    return Settings.from_mapping(values)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(datetime(2026, 11, 29, 10, 0, tzinfo=DHAKA).astimezone(UTC))


@pytest.fixture
def client(tmp_path: Path, clock: FixedClock) -> Iterator[TestClient]:
    with TestClient(create_app(development_settings(tmp_path), clock)) as opened:
        yield opened


def sign_in(client: TestClient, who: str) -> None:
    response = client.get("/test-login", params={"as": who}, follow_redirects=False)
    assert response.status_code == 303


def test_a_signed_out_visitor_is_sent_to_sign_in_and_back(client: TestClient) -> None:
    response = client.get("/areas/hall?date=2026-12-01", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/login?next=%2Fareas%2Fhall%3Fdate%3D2026-12-01"


def test_test_login_returns_to_the_page_the_visitor_wanted(client: TestClient) -> None:
    response = client.get(
        "/test-login", params={"as": "member", "next": "/areas/hall"}, follow_redirects=False
    )

    assert response.headers["location"] == "/areas/hall"


@pytest.mark.parametrize("target", ["https://evil.example/", "//evil.example/", "no-slash"])
def test_sign_in_never_redirects_off_site(client: TestClient, target: str) -> None:
    response = client.get(
        "/test-login", params={"as": "member", "next": target}, follow_redirects=False
    )

    assert response.headers["location"] == "/"


def test_the_overview_links_to_every_area_and_the_meeting_room(client: TestClient) -> None:
    sign_in(client, "member")

    html = client.get("/").text

    links = {
        found["href"].split("?")[0]
        for found in elements(html)
        if found["tag"] == "a" and "href" in found
    }
    assert {"/areas/hall", "/areas/square-room", "/meeting-room"} <= links
    assert "10 of 10 free" in html
    assert "7 of 7 free" in html
    assert "1 of 1 free" in html


def test_the_hall_page_lists_ten_desks_each_with_an_accessible_name(client: TestClient) -> None:
    sign_in(client, "member")

    spaces = spaces_on(client.get("/areas/hall").text)

    assert list(spaces) == [f"a1-d{n}" for n in range(1, 11)]
    assert spaces["a1-d3"] == "Hall, Desk 3, free"


def test_the_square_room_page_lists_seven_desks(client: TestClient) -> None:
    sign_in(client, "member")

    spaces = spaces_on(client.get("/areas/square-room").text)

    assert list(spaces) == [f"a2-d{n}" for n in range(1, 8)]
    assert spaces["a2-d7"] == "Square Room, Desk 7, free"


def test_the_meeting_room_page_shows_capacity_and_its_slots(client: TestClient) -> None:
    sign_in(client, "member")

    html = client.get("/meeting-room").text

    assert spaces_on(html) == {"mr1": "Meeting Room, free"}
    assert "Seats 8" in html
    slots = [found["data-slot-start"] for found in elements(html) if "data-slot-start" in found]
    assert slots[0] == "09:00"
    assert slots[-1] == "17:30"
    assert len(slots) == 18


def test_the_smoke_test_desk_is_never_shown_anywhere(client: TestClient) -> None:
    sign_in(client, "admin")

    pages = [client.get(path).text for path in ("/", "/areas/hall", "/areas/square-room")]
    pages.append(client.get("/meeting-room").text)
    pages.append(client.get("/api/state").text)

    assert all("smoke" not in page.lower() for page in pages)


def test_an_unknown_area_is_not_found(client: TestClient) -> None:
    sign_in(client, "member")

    assert client.get("/areas/cellar").status_code == 404


def test_a_bad_date_is_refused_with_a_hint(client: TestClient) -> None:
    sign_in(client, "member")

    response = client.get("/?date=tomorrow")

    assert response.status_code == 400
    assert "YYYY-MM-DD" in response.text


def test_dates_outside_the_window_say_they_are_view_only(client: TestClient) -> None:
    sign_in(client, "member")

    inside = client.get("/areas/hall?date=2026-12-13").text
    outside = client.get("/areas/hall?date=2026-12-14").text

    assert "view only" not in inside
    assert "view only" in outside


def test_the_page_defaults_to_today_in_dhaka(client: TestClient, clock: FixedClock) -> None:
    clock.instant = datetime(2026, 11, 29, 20, 30, tzinfo=UTC)
    sign_in(client, "member")

    assert "Mon 30 Nov" in client.get("/").text


def test_the_state_endpoint_returns_the_agreed_shape(client: TestClient) -> None:
    sign_in(client, "member")

    response = client.get("/api/state", params={"date": "2026-11-29"})

    state = cast(dict[str, Any], response.json())
    assert response.status_code == 200
    assert state["date"] == "2026-11-29"
    assert state["readonly"] is False
    spaces = cast(list[dict[str, Any]], state["spaces"])
    assert len(spaces) == 18
    assert spaces[2] == {
        "id": "a1-d3",
        "kind": "desk",
        "area": "hall",
        "label": "Desk 3",
        "state": "free",
        "owner": None,
    }
    room = spaces[-1]
    assert {key: room[key] for key in ("id", "kind", "label", "capacity", "state")} == {
        "id": "mr1",
        "kind": "room",
        "label": "Meeting Room",
        "capacity": 8,
        "state": "free",
    }
    assert room["slots"][0] == {"start": "09:00", "end": "09:30", "state": "free"}
    assert len(room["slots"]) == 18


def test_the_state_endpoint_defaults_to_today(client: TestClient) -> None:
    sign_in(client, "member")

    assert client.get("/api/state").json()["date"] == "2026-11-29"


def test_the_state_endpoint_refuses_signed_out_callers_with_json(client: TestClient) -> None:
    response = client.get("/api/state")

    assert response.status_code == 401
    assert "/login" in response.json()["next"]


def test_test_login_can_sign_in_as_a_specific_email_and_admin_comes_from_the_list(
    client: TestClient,
) -> None:
    sign_in(client, "Boss@Example.test")
    admin_page = client.get("/").text
    client.post("/logout")
    sign_in(client, "rk@example.test")
    member_page = client.get("/").text

    assert "Boss" in admin_page
    assert "Admin" in admin_page
    assert "Rk" in member_page
    assert "Admin" not in member_page


def test_signing_in_as_admin_uses_the_configured_admin_email(client: TestClient) -> None:
    sign_in(client, "admin")

    assert "boss@example.test" in client.get("/").text


def test_sign_out_returns_to_sign_in(client: TestClient) -> None:
    sign_in(client, "member")

    client.post("/logout")

    assert client.get("/", follow_redirects=False).status_code == 303


def test_test_login_does_not_exist_without_the_development_setting(
    tmp_path: Path, clock: FixedClock
) -> None:
    settings = development_settings(tmp_path, DEVICEDESK_TEST_LOGIN="0")

    with TestClient(create_app(settings, clock)) as client:
        response = client.get("/test-login", params={"as": "admin"}, follow_redirects=False)
        login_page = client.get("/login")

    assert response.status_code == 404
    assert login_page.status_code == 200
    assert "test-login" not in login_page.text


def test_the_login_page_offers_test_login_in_development(client: TestClient) -> None:
    assert "/test-login?as=member" in client.get("/login").text


def test_the_app_entry_point_refuses_to_start_with_production_settings_and_test_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEVICEDESK_ENV", "production")
    monkeypatch.setenv("DEVICEDESK_TEST_LOGIN", "1")
    monkeypatch.setenv("DEVICEDESK_SESSION_SECRET", "x" * 32)
    monkeypatch.setenv("DEVICEDESK_DATABASE", str(tmp_path / "devicedesk.sqlite3"))

    with pytest.raises(SettingsError):
        create_app_from_environment()

    assert not (tmp_path / "devicedesk.sqlite3").exists()


def test_the_app_entry_point_starts_with_development_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEVICEDESK_ENV", "development")
    monkeypatch.setenv("DEVICEDESK_TEST_LOGIN", "1")
    monkeypatch.setenv("DEVICEDESK_DATABASE", str(tmp_path / "devicedesk.sqlite3"))

    with TestClient(create_app_from_environment()) as started:
        assert started.get("/login").status_code == 200
