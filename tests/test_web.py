import base64
import datetime as dt
import json
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

from devicedesk.booking import Clock
from devicedesk.layout import LayoutError
from devicedesk.web import Environment, Settings, create_app, parse_settings

NOW = dt.datetime(2026, 11, 29, 10, 0, tzinfo=dt.timezone(dt.timedelta(hours=6)))
STRONG_SECRET = "p" * 40
HALL_DESKS = [f"a1-d{n}" for n in range(1, 11)]
SQUARE_ROOM_DESKS = [f"a2-d{n}" for n in range(1, 8)]


class SpaceCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.spaces: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if "data-desk-id" in found or "data-room-id" in found:
            self.spaces.append(found)


def spaces_in(page: str) -> list[dict[str, str | None]]:
    collector = SpaceCollector()
    collector.feed(page)
    return collector.spaces


def fixed(instant: dt.datetime) -> Clock:
    return lambda: instant


def development_settings(tmp_path: Path, **extra: str) -> Settings:
    return parse_settings(
        {
            "DEVICEDESK_ENV": "development",
            "DEVICEDESK_TEST_LOGIN": "1",
            "DEVICEDESK_DATABASE": str(tmp_path / "devicedesk.sqlite3"),
            **extra,
        }
    )


def production_settings(tmp_path: Path) -> Settings:
    return parse_settings(
        {
            "DEVICEDESK_ENV": "production",
            "DEVICEDESK_SESSION_SECRET": STRONG_SECRET,
            "DEVICEDESK_DATABASE": str(tmp_path / "devicedesk.sqlite3"),
        }
    )


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(
        create_app(development_settings(tmp_path), fixed(NOW)), follow_redirects=False
    )


@pytest.fixture
def member(client: TestClient) -> TestClient:
    response = client.get("/test-login", params={"as": "member", "next": "/"})
    assert response.status_code == 303
    return client


def forged_cookie(secret: str, email: str) -> str:
    payload = json.dumps({"id": f"test-login:{email}", "email": email, "name": "Forger"})
    signed = TimestampSigner(secret).sign(base64.b64encode(payload.encode()))
    return signed.decode()


def test_signed_out_visitor_is_sent_to_sign_in_and_back(client: TestClient) -> None:
    response = client.get("/areas/hall")
    assert response.status_code == 303
    assert response.headers["location"] == "/login?next=/areas/hall"


def test_state_endpoint_refuses_a_signed_out_caller(client: TestClient) -> None:
    assert client.get("/api/state").status_code == 401


def test_test_login_as_a_member_returns_to_the_page_asked_for(client: TestClient) -> None:
    response = client.get("/test-login", params={"as": "member", "next": "/areas/hall"})
    assert response.status_code == 303
    assert response.headers["location"] == "/areas/hall"
    assert client.get("/areas/hall").status_code == 200


def test_test_login_will_not_redirect_to_another_site(client: TestClient) -> None:
    response = client.get("/test-login", params={"as": "member", "next": "//evil.example"})
    assert response.headers["location"] == "/"


def test_test_login_refuses_an_unknown_identity(client: TestClient) -> None:
    assert client.get("/test-login", params={"as": "nobody at all"}).status_code == 400


def test_test_login_as_an_admin_signs_in_the_configured_admin(client: TestClient) -> None:
    client.get("/test-login", params={"as": "admin"})
    assert "admin@devicedesk.test" in client.get("/").text


def test_test_login_as_a_specific_email_signs_in_that_email(client: TestClient) -> None:
    client.get("/test-login", params={"as": "rk@example.com"})
    assert "rk@example.com" in client.get("/").text


def test_signing_out_ends_the_session(member: TestClient) -> None:
    member.post("/logout")
    assert member.get("/").status_code == 303


def test_login_page_offers_test_login_when_it_is_on(client: TestClient) -> None:
    response = client.get("/login")
    assert response.status_code == 200
    assert "/test-login" in response.text


def test_without_the_development_setting_test_login_does_not_exist(tmp_path: Path) -> None:
    settings = parse_settings(
        {
            "DEVICEDESK_ENV": "development",
            "DEVICEDESK_DATABASE": str(tmp_path / "devicedesk.sqlite3"),
        }
    )
    client = TestClient(create_app(settings, fixed(NOW)), follow_redirects=False)
    assert client.get("/test-login", params={"as": "admin"}).status_code == 404
    assert "/test-login" not in client.get("/login").text


def test_with_production_settings_test_login_does_not_exist(tmp_path: Path) -> None:
    client = TestClient(
        create_app(production_settings(tmp_path), fixed(NOW)), follow_redirects=False
    )
    assert client.get("/test-login", params={"as": "admin"}).status_code == 404
    assert client.get("/areas/hall").status_code == 303


def test_a_correctly_signed_session_cookie_is_trusted(tmp_path: Path) -> None:
    settings = development_settings(tmp_path)
    client = TestClient(create_app(settings, fixed(NOW)), follow_redirects=False)
    client.cookies.set(
        "devicedesk_session", forged_cookie(settings.session_secret, "rk@example.com")
    )
    assert client.get("/").status_code == 200


def test_a_session_cookie_signed_with_the_development_key_is_not_trusted_in_production(
    tmp_path: Path,
) -> None:
    development_key = development_settings(tmp_path).session_secret
    client = TestClient(
        create_app(production_settings(tmp_path), fixed(NOW)), follow_redirects=False
    )
    client.cookies.set(
        "devicedesk_session", forged_cookie(development_key, "admin@devicedesk.test")
    )
    assert client.get("/").status_code == 303


def test_production_settings_cannot_be_built_with_test_login_on(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="test login"):
        Settings(
            environment=Environment.PRODUCTION,
            session_secret=STRONG_SECRET,
            test_login_enabled=True,
            admin_emails=(),
            database_path=tmp_path / "devicedesk.sqlite3",
            layout_path=None,
            host="127.0.0.1",
            port=8000,
        )


def test_startup_fails_when_the_layout_data_is_bad(tmp_path: Path) -> None:
    bad_layout = tmp_path / "layout.yaml"
    bad_layout.write_text("areas: []\n", encoding="utf-8")
    settings = development_settings(tmp_path, DEVICEDESK_LAYOUT=str(bad_layout))
    with pytest.raises(LayoutError):
        create_app(settings, fixed(NOW))


def test_office_overview_shows_how_many_spaces_are_free_in_each_place(member: TestClient) -> None:
    page = member.get("/").text
    assert "Hall" in page
    assert "10 of 10 free" in page
    assert "Square Room" in page
    assert "7 of 7 free" in page
    assert "Meeting Room" in page
    assert "1 of 1 free" in page


def test_hall_page_lists_every_hall_desk_with_an_accessible_name(member: TestClient) -> None:
    spaces = spaces_in(member.get("/areas/hall").text)
    assert [space["data-desk-id"] for space in spaces] == HALL_DESKS
    assert spaces[2]["aria-label"] == "Hall, Desk 3, free"


def test_square_room_page_lists_every_square_room_desk(member: TestClient) -> None:
    spaces = spaces_in(member.get("/areas/square-room").text)
    assert [space["data-desk-id"] for space in spaces] == SQUARE_ROOM_DESKS
    assert spaces[6]["aria-label"] == "Square Room, Desk 7, free"


def test_meeting_room_page_lists_the_room_with_its_capacity(member: TestClient) -> None:
    spaces = spaces_in(member.get("/meeting-rooms").text)
    assert [space["data-room-id"] for space in spaces] == ["mr1"]
    assert spaces[0]["aria-label"] == "Meeting Room, capacity 8, free"


def test_meeting_room_page_shows_every_slot(member: TestClient) -> None:
    page = member.get("/meeting-rooms").text
    dash = chr(0x2013)
    assert f"09:00{dash}09:30" in page
    assert f"17:30{dash}18:00" in page


def test_meeting_room_page_shows_the_room_name_once_in_the_body(member: TestClient) -> None:
    page = member.get("/meeting-rooms").text
    body = page.split("<main>", maxsplit=1)[1]
    assert body.count(">Meeting Room<") == 1
    assert "Meeting Room timeline" not in body


def test_a_free_space_is_not_styled_as_mine(member: TestClient) -> None:
    page = member.get("/areas/hall").text
    assert "space-free" in page
    assert "space-mine" not in page


def test_the_header_shows_only_the_email_of_the_signed_in_person(member: TestClient) -> None:
    header = member.get("/").text.split("</header>", maxsplit=1)[0]
    assert "member@devicedesk.test" in header
    assert "(member@devicedesk.test)" not in header


def test_unknown_area_is_not_found(member: TestClient) -> None:
    assert member.get("/areas/lobby").status_code == 404


def test_the_smoke_test_desk_is_never_shown(member: TestClient) -> None:
    for path in ["/", "/areas/hall", "/areas/square-room", "/meeting-rooms"]:
        page = member.get(path).text
        assert "smoke" not in page.lower()


def test_a_date_outside_the_booking_window_is_marked_read_only(member: TestClient) -> None:
    inside = member.get("/areas/hall", params={"date": "2026-12-01"}).text
    outside = member.get("/areas/hall", params={"date": "2026-12-14"}).text
    assert "Read-only" not in inside
    assert "Read-only" in outside


def test_dates_are_shown_in_the_agreed_format(member: TestClient) -> None:
    assert "Tue 1 Dec" in member.get("/areas/hall", params={"date": "2026-12-01"}).text


def test_pages_default_to_today_in_dhaka(member: TestClient) -> None:
    assert "Sun 29 Nov" in member.get("/").text


def test_a_bad_date_is_refused(member: TestClient) -> None:
    assert member.get("/areas/hall", params={"date": "tomorrow"}).status_code == 422


def test_state_endpoint_returns_the_agreed_shape(member: TestClient) -> None:
    response = member.get("/api/state", params={"date": "2026-12-01"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["date"] == "2026-12-01"
    assert payload["readonly"] is False
    ids = [space["id"] for space in payload["spaces"]]
    assert ids == [*HALL_DESKS, *SQUARE_ROOM_DESKS, "mr1"]
    assert payload["spaces"][0] == {
        "id": "a1-d1",
        "kind": "desk",
        "area": "hall",
        "label": "Desk 1",
        "state": "free",
        "owner": None,
    }
    room = payload["spaces"][-1]
    assert room["capacity"] == 8
    assert len(room["slots"]) == 18
    assert room["slots"][0] == {"start": "09:00", "end": "09:30", "state": "free"}


def test_state_endpoint_defaults_to_today(member: TestClient) -> None:
    assert member.get("/api/state").json()["date"] == "2026-11-29"


def test_state_endpoint_never_lists_the_smoke_test_desk(member: TestClient) -> None:
    ids = [space["id"] for space in member.get("/api/state").json()["spaces"]]
    assert "smoke-d1" not in ids


def test_version_endpoint_reports_the_git_sha_from_the_environment(tmp_path: Path) -> None:
    settings = development_settings(tmp_path, GIT_SHA="abc1234")
    client = TestClient(create_app(settings, fixed(NOW)), follow_redirects=False)
    assert client.get("/api/version").json() == {"git_sha": "abc1234"}


def test_version_endpoint_says_unknown_without_a_git_sha(client: TestClient) -> None:
    assert client.get("/api/version").json() == {"git_sha": "unknown"}


def test_version_endpoint_needs_no_sign_in_in_production(tmp_path: Path) -> None:
    client = TestClient(
        create_app(production_settings(tmp_path), fixed(NOW)), follow_redirects=False
    )
    assert client.get("/api/version").status_code == 200
