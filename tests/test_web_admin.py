import datetime as dt
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from devicedesk.web import Settings, create_app, parse_settings

DHAKA = dt.timezone(dt.timedelta(hours=6))
NOW = dt.datetime(2026, 11, 29, 10, 0, tzinfo=DHAKA)
MONDAY = "2026-11-30"
TUESDAY = "2026-12-01"
EN_DASH = chr(0x2013)


def development_settings(tmp_path: Path) -> Settings:
    return parse_settings(
        {
            "DEVICEDESK_ENV": "development",
            "DEVICEDESK_TEST_LOGIN": "1",
            "DEVICEDESK_DATABASE": str(tmp_path / "devicedesk.sqlite3"),
        }
    )


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.holds: list[dict[str, str | None]] = []
        self.spaces: dict[str, str | None] = {}
        self.bookings: list[dict[str, str | None]] = []
        self.cancel_links: list[str] = []
        self.reasons: list[str] = []
        self.forms: list[str] = []
        self.nav: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if "data-hold-booking-id" in found:
            self.holds.append(found)
        if "data-admin-space" in found:
            self.spaces[found["data-admin-space"] or ""] = found.get("aria-label")
        if "data-booking-id" in found:
            self.bookings.append(found)
        href = found.get("href")
        if tag == "a" and href is not None and "data-cancel-link" in found:
            self.cancel_links.append(href)
        if tag == "a" and href is not None:
            self.nav.append(href)
        if tag == "form":
            self.forms.append(found.get("action") or "")
        reason = found.get("data-refusal")
        if reason is not None:
            self.reasons.append(reason)


def read(text: str) -> Page:
    page = Page()
    page.feed(text)
    return page


class Office:
    def __init__(self, tmp_path: Path) -> None:
        self.now = NOW
        self.app = create_app(development_settings(tmp_path), lambda: self.now)

    def person(self, who: str) -> TestClient:
        client = TestClient(self.app, follow_redirects=False)
        client.get("/test-login", params={"as": who})
        return client


@pytest.fixture
def office(tmp_path: Path) -> Office:
    return Office(tmp_path)


def book_desk(client: TestClient, desk: str, date: str) -> str:
    assert client.post(f"/desks/{desk}/book", data={"date": date}).status_code == 303
    (entry,) = [
        entry
        for entry in read(client.get("/my-bookings").text).bookings
        if entry["data-date"] == date
    ]
    return entry["data-booking-id"] or ""


def test_the_admin_page_needs_sign_in(office: Office) -> None:
    client = TestClient(office.app, follow_redirects=False)
    response = client.get("/admin")
    assert response.status_code == 303
    assert response.headers["location"].startswith("/login")


def test_members_get_a_refusal_not_the_admin_page(office: Office) -> None:
    rahim = office.person("rahim.khan@example.com")
    response = rahim.get("/admin", params={"date": MONDAY})
    assert response.status_code == 403
    assert read(response.text).reasons == ["not_admin"]
    assert "data-admin-space" not in response.text


def test_the_admin_page_lists_every_space_for_the_date(office: Office) -> None:
    admin = office.person("admin")
    page = admin.get("/admin", params={"date": MONDAY})
    assert page.status_code == 200
    spaces = read(page.text).spaces
    assert spaces["a1-d3"] == "Hall, Desk 3, free"
    assert spaces["mr1"] == "Meeting Room, free"
    assert "smoke-d1" not in spaces
    assert len(spaces) == 17 + 1


def test_the_admin_page_shows_each_owner_and_booking_times(office: Office) -> None:
    rahim = office.person("rahim.khan@example.com")
    sara = office.person("sara.jahan@example.com")
    book_desk(rahim, "a1-d3", MONDAY)
    assert (
        sara.post(
            "/rooms/mr1/book", data={"date": MONDAY, "start": "10:00", "end": "11:00"}
        ).status_code
        == 303
    )
    admin = office.person("admin")
    page = admin.get("/admin", params={"date": MONDAY}).text
    holds = read(page).holds
    assert [(hold["data-space-id"], hold["data-owner"]) for hold in holds] == [
        ("a1-d3", "rahim.khan"),
        ("mr1", "sara.jahan"),
    ]
    text = re.sub(r"<[^>]+>", " ", page)
    assert "all day" in text
    assert f"10:00{EN_DASH}11:00" in text
    assert "Mon 30 Nov" in text


def test_the_admin_page_defaults_to_today(office: Office) -> None:
    admin = office.person("admin")
    assert "Sun 29 Nov" in admin.get("/admin").text


def test_each_hold_has_a_cancel_link_for_the_admin(office: Office) -> None:
    rahim = office.person("rahim.khan@example.com")
    booking_id = book_desk(rahim, "a1-d3", MONDAY)
    admin = office.person("admin")
    page = admin.get("/admin", params={"date": MONDAY}).text
    assert read(page).cancel_links == [f"/bookings/{booking_id}/cancel"]


def test_the_admin_page_has_no_booking_controls(office: Office) -> None:
    admin = office.person("admin")
    page = admin.get("/admin", params={"date": MONDAY}).text
    found = read(page)
    assert not any("/book" in address for address in found.forms + found.nav)


def test_the_admin_link_is_shown_to_admins_only(office: Office) -> None:
    assert "/admin" in read(office.person("admin").get("/").text).nav
    assert "/admin" not in read(office.person("rahim.khan@example.com").get("/").text).nav


def test_an_admin_cancels_anyones_booking_and_returns_to_the_admin_page(office: Office) -> None:
    rahim = office.person("rahim.khan@example.com")
    booking_id = book_desk(rahim, "a1-d3", MONDAY)
    admin = office.person("admin")
    looked = admin.get(f"/bookings/{booking_id}/cancel")
    assert looked.status_code == 200
    assert "Confirm cancellation" in looked.text
    assert "someone else" in looked.text
    pressed = admin.post(f"/bookings/{booking_id}/cancel")
    assert pressed.status_code == 303
    assert pressed.headers["location"] == f"/admin?date={MONDAY}"
    assert read(admin.get("/admin", params={"date": MONDAY}).text).holds == []


def test_the_owner_sees_cancelled_by_admin_on_my_bookings(office: Office) -> None:
    rahim = office.person("rahim.khan@example.com")
    booking_id = book_desk(rahim, "a1-d3", MONDAY)
    office.person("admin").post(f"/bookings/{booking_id}/cancel")
    page = rahim.get("/my-bookings").text
    (entry,) = read(page).bookings
    assert entry["data-booking-status"] == "cancelled"
    assert "Cancelled by admin" in page
    assert "Cancelled by you" not in page


def test_an_admin_cancelling_a_room_booking_frees_the_slots(office: Office) -> None:
    sara = office.person("sara.jahan@example.com")
    sara.post("/rooms/mr1/book", data={"date": MONDAY, "start": "10:00", "end": "11:00"})
    (entry,) = read(sara.get("/my-bookings").text).bookings
    office.person("admin").post(f"/bookings/{entry['data-booking-id']}/cancel")
    state = sara.get("/api/state", params={"date": MONDAY}).json()
    room = next(space for space in state["spaces"] if space["id"] == "mr1")
    assert room["state"] == "free"
    assert "Cancelled by admin" in sara.get("/my-bookings").text


def test_an_admin_cancelling_their_own_booking_goes_back_to_my_bookings(office: Office) -> None:
    admin = office.person("admin")
    booking_id = book_desk(admin, "a1-d3", MONDAY)
    response = admin.post(f"/bookings/{booking_id}/cancel")
    assert response.headers["location"] == "/my-bookings"
    assert "Cancelled by you" in admin.get("/my-bookings").text


def test_a_member_still_cannot_cancel_someone_elses_booking(office: Office) -> None:
    rahim = office.person("rahim.khan@example.com")
    sara = office.person("sara.jahan@example.com")
    booking_id = book_desk(rahim, "a1-d3", MONDAY)
    assert sara.post(f"/bookings/{booking_id}/cancel").status_code == 403
    assert "Cancelled" not in rahim.get("/my-bookings").text


def test_cancelling_from_the_admin_page_for_an_ended_booking_is_refused(office: Office) -> None:
    rahim = office.person("rahim.khan@example.com")
    booking_id = book_desk(rahim, "a1-d3", MONDAY)
    admin = office.person("admin")
    office.now = dt.datetime(2026, 12, 1, 9, 0, tzinfo=DHAKA)
    refused = admin.post(f"/bookings/{booking_id}/cancel")
    assert refused.status_code == 409
    page = admin.get("/admin", params={"date": MONDAY}).text
    assert read(page).cancel_links == []


@pytest.mark.parametrize("field", ["owner", "owner_id", "member", "for", "on_behalf_of"])
def test_the_interface_refuses_booking_a_desk_for_someone_else(office: Office, field: str) -> None:
    admin = office.person("admin")
    response = admin.post("/desks/a1-d3/book", data={"date": MONDAY, field: "sara.jahan"})
    assert response.status_code == 403
    assert read(response.text).reasons == ["booking_for_someone_else"]
    assert read(admin.get("/my-bookings").text).bookings == []
    taken = admin.get("/areas/hall", params={"date": MONDAY}).text
    assert "Hall, Desk 3, free" in taken


def test_the_interface_refuses_a_desk_booking_page_for_someone_else(office: Office) -> None:
    admin = office.person("admin")
    response = admin.get("/desks/a1-d3/book", params={"date": MONDAY, "owner": "sara.jahan"})
    assert response.status_code == 403


def test_the_interface_refuses_booking_the_room_for_someone_else(office: Office) -> None:
    admin = office.person("admin")
    data = {"date": MONDAY, "start": "10:00", "end": "11:00", "owner": "sara.jahan"}
    response = admin.post("/rooms/mr1/book", data=data)
    assert response.status_code == 403
    assert read(response.text).reasons == ["booking_for_someone_else"]
    assert read(admin.get("/my-bookings").text).bookings == []
    page = admin.get(
        "/rooms/mr1/book",
        params={"date": MONDAY, "start": "10:00", "end": "11:00", "owner": "sara.jahan"},
    )
    assert page.status_code == 403


def test_an_admin_booking_is_always_their_own(office: Office) -> None:
    admin = office.person("admin")
    book_desk(admin, "a1-d3", MONDAY)
    sara = office.person("sara.jahan@example.com")
    assert read(sara.get("/my-bookings").text).bookings == []
