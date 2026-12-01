import datetime as dt
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from devicedesk.booking import Clock
from devicedesk.web import Settings, create_app, parse_settings

DHAKA = dt.timezone(dt.timedelta(hours=6))
NOW = dt.datetime(2026, 11, 29, 10, 0, tzinfo=DHAKA)
MONDAY = "2026-11-30"
TUESDAY = "2026-12-01"
WEDNESDAY = "2026-12-02"


def development_settings(tmp_path: Path) -> Settings:
    return parse_settings(
        {
            "DEVICEDESK_ENV": "development",
            "DEVICEDESK_TEST_LOGIN": "1",
            "DEVICEDESK_DATABASE": str(tmp_path / "devicedesk.sqlite3"),
        }
    )


class MovableClock:
    def __init__(self, instant: dt.datetime) -> None:
        self.instant = instant

    def __call__(self) -> dt.datetime:
        return self.instant


def person(app_clock: Clock, tmp_path: Path, who: str) -> TestClient:
    client = TestClient(create_app(development_settings(tmp_path), app_clock))
    client.follow_redirects = False
    client.get("/test-login", params={"as": who})
    return client


@pytest.fixture
def member(tmp_path: Path) -> TestClient:
    return person(lambda: NOW, tmp_path, "member")


def two_people(tmp_path: Path) -> tuple[TestClient, TestClient]:
    app = create_app(development_settings(tmp_path), lambda: NOW)
    first = TestClient(app, follow_redirects=False)
    second = TestClient(app, follow_redirects=False)
    first.get("/test-login", params={"as": "rahim.khan@example.com"})
    second.get("/test-login", params={"as": "sara.jahan@example.com"})
    return first, second


class PageCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.bookings: list[dict[str, str | None]] = []
        self.cancel_links: list[str] = []
        self.reasons: list[str] = []
        self.links: list[str] = []
        self.desks: dict[str, str | None] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if "data-booking-id" in found:
            self.bookings.append(found)
        if "data-desk-id" in found:
            self.desks[found["data-desk-id"] or ""] = found.get("aria-label")
        href = found.get("href")
        if tag == "a" and href is not None:
            if "data-cancel-link" in found:
                self.cancel_links.append(href)
            if "data-refusal-link" in found:
                self.links.append(href)
        reason = found.get("data-refusal")
        if reason is not None:
            self.reasons.append(reason)


def read(page: str) -> PageCollector:
    collector = PageCollector()
    collector.feed(page)
    return collector


def book_for(client: TestClient, desk_id: str, date: str) -> str:
    assert client.post(f"/desks/{desk_id}/book", data={"date": date}).status_code == 303
    found = [
        entry
        for entry in read(client.get("/my-bookings").text).bookings
        if entry["data-date"] == date
    ]
    assert len(found) == 1
    return found[0]["data-booking-id"] or ""


def test_my_bookings_needs_sign_in(tmp_path: Path) -> None:
    client = TestClient(
        create_app(development_settings(tmp_path), lambda: NOW), follow_redirects=False
    )
    response = client.get("/my-bookings")
    assert response.status_code == 303
    assert response.headers["location"].startswith("/login")


def test_my_bookings_is_linked_from_every_page(member: TestClient) -> None:
    assert 'href="/my-bookings"' in member.get("/").text
    assert 'href="/my-bookings"' in member.get("/areas/hall").text


def test_my_bookings_with_nothing_booked_says_so(member: TestClient) -> None:
    page = member.get("/my-bookings")
    assert page.status_code == 200
    assert read(page.text).bookings == []
    assert "You have no Bookings yet" in page.text


def test_my_bookings_shows_a_booking_with_its_place_and_dhaka_day(member: TestClient) -> None:
    member.post("/desks/a1-d3/book", data={"date": MONDAY})
    page = member.get("/my-bookings").text
    (entry,) = read(page).bookings
    assert entry["data-booking-status"] == "upcoming"
    assert entry["data-date"] == MONDAY
    assert "Hall, Desk 3" in page
    assert "Mon 30 Nov, all day" in page


def test_my_bookings_lists_upcoming_first_then_cancelled(member: TestClient) -> None:
    first = book_for(member, "a1-d3", MONDAY)
    second = book_for(member, "a1-d3", TUESDAY)
    third = book_for(member, "a1-d3", WEDNESDAY)
    member.post(f"/bookings/{second}/cancel")
    entries = read(member.get("/my-bookings").text).bookings
    order = [(entry["data-booking-id"], entry["data-booking-status"]) for entry in entries]
    assert order == [(first, "upcoming"), (third, "upcoming"), (second, "cancelled")]


def test_upcoming_bookings_offer_cancel_and_cancelled_ones_do_not(member: TestClient) -> None:
    first = book_for(member, "a1-d3", MONDAY)
    second = book_for(member, "a1-d3", TUESDAY)
    member.post(f"/bookings/{second}/cancel")
    assert read(member.get("/my-bookings").text).cancel_links == [f"/bookings/{first}/cancel"]


def test_the_cancel_page_names_the_booking_and_cancels_nothing_by_looking(
    member: TestClient,
) -> None:
    booking_id = book_for(member, "a1-d3", MONDAY)
    page = member.get(f"/bookings/{booking_id}/cancel")
    assert page.status_code == 200
    assert "Hall, Desk 3" in page.text
    assert "Mon 30 Nov" in page.text
    assert "Confirm cancellation" in page.text
    hall = member.get("/areas/hall", params={"date": MONDAY}).text
    assert read(hall).desks["a1-d3"] == "Hall, Desk 3, mine"


def test_confirming_cancels_and_returns_to_my_bookings(member: TestClient) -> None:
    booking_id = book_for(member, "a1-d3", MONDAY)
    response = member.post(f"/bookings/{booking_id}/cancel")
    assert response.status_code == 303
    assert response.headers["location"] == "/my-bookings"
    page = member.get("/my-bookings").text
    (entry,) = read(page).bookings
    assert entry["data-booking-status"] == "cancelled"
    assert "Cancelled by you" in page
    assert read(page).cancel_links == []


def test_a_cancelled_desk_is_free_for_everyone_on_the_next_read(tmp_path: Path) -> None:
    rahim, sara = two_people(tmp_path)
    booking_id = book_for(rahim, "a1-d3", MONDAY)
    assert "space-taken" in sara.get("/areas/hall", params={"date": MONDAY}).text
    rahim.post(f"/bookings/{booking_id}/cancel")
    page = sara.get("/areas/hall", params={"date": MONDAY}).text
    assert read(page).desks["a1-d3"] == "Hall, Desk 3, free"
    assert f"/desks/a1-d3/book?date={MONDAY}" in page
    spaces = sara.get("/api/state", params={"date": MONDAY}).json()["spaces"]
    assert next(space for space in spaces if space["id"] == "a1-d3")["state"] == "free"


def test_someone_else_cannot_cancel_a_booking(tmp_path: Path) -> None:
    rahim, sara = two_people(tmp_path)
    booking_id = book_for(rahim, "a1-d3", MONDAY)
    looked = sara.get(f"/bookings/{booking_id}/cancel")
    assert looked.status_code == 403
    assert read(looked.text).reasons == ["not_owner"]
    assert "Confirm cancellation" not in looked.text
    pressed = sara.post(f"/bookings/{booking_id}/cancel")
    assert pressed.status_code == 403
    assert read(pressed.text).reasons == ["not_owner"]
    hall = rahim.get("/areas/hall", params={"date": MONDAY}).text
    assert read(hall).desks["a1-d3"] == "Hall, Desk 3, mine"


def test_someone_elses_booking_never_appears_on_my_bookings(tmp_path: Path) -> None:
    rahim, sara = two_people(tmp_path)
    book_for(rahim, "a1-d3", MONDAY)
    assert read(sara.get("/my-bookings").text).bookings == []


def test_cancelling_twice_is_refused_clearly(member: TestClient) -> None:
    booking_id = book_for(member, "a1-d3", MONDAY)
    member.post(f"/bookings/{booking_id}/cancel")
    again = member.post(f"/bookings/{booking_id}/cancel")
    assert again.status_code == 409
    found = read(again.text)
    assert found.reasons == ["already_cancelled"]
    assert found.links == ["/my-bookings"]


def test_an_unknown_booking_is_not_found(member: TestClient) -> None:
    assert member.get("/bookings/999/cancel").status_code == 404
    assert member.post("/bookings/999/cancel").status_code == 404


def test_a_booking_that_has_ended_has_no_cancel_control_and_cannot_be_cancelled(
    tmp_path: Path,
) -> None:
    clock = MovableClock(NOW)
    member = person(clock, tmp_path, "member")
    booking_id = book_for(member, "a1-d3", MONDAY)
    clock.instant = dt.datetime(2026, 12, 1, 9, 0, tzinfo=DHAKA)
    page = member.get("/my-bookings").text
    (entry,) = read(page).bookings
    assert entry["data-booking-status"] == "past"
    assert read(page).cancel_links == []
    assert "Past" in re.sub(r"<[^>]+>", " ", page)
    looked = member.get(f"/bookings/{booking_id}/cancel")
    assert looked.status_code == 409
    assert read(looked.text).reasons == ["booking_ended"]
    assert member.post(f"/bookings/{booking_id}/cancel").status_code == 409


def test_a_signed_out_visitor_cannot_cancel(tmp_path: Path) -> None:
    client = TestClient(
        create_app(development_settings(tmp_path), lambda: NOW), follow_redirects=False
    )
    assert client.get("/bookings/1/cancel").status_code == 303
    response = client.post("/bookings/1/cancel")
    assert response.status_code == 303
    assert response.headers["location"].startswith("/login")


def test_an_admin_cancels_their_own_booking(tmp_path: Path) -> None:
    admin = person(lambda: NOW, tmp_path, "admin")
    booking_id = book_for(admin, "a1-d3", MONDAY)
    assert admin.post(f"/bookings/{booking_id}/cancel").status_code == 303
    assert "Cancelled by you" in admin.get("/my-bookings").text
