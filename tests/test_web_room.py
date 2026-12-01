import datetime as dt
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from devicedesk.web import Settings, create_app, parse_settings

DHAKA = dt.timezone(dt.timedelta(hours=6))
NOW = dt.datetime(2026, 11, 29, 10, 0, tzinfo=DHAKA)
SUNDAY = "2026-11-29"
MONDAY = "2026-11-30"
FRIDAY = "2026-12-04"
DAY_FIFTEEN = "2026-12-14"
DASH = chr(0x2013)
CONFIRM_BUTTON = "Confirm booking"
BOOK_FIELDS = {"date": MONDAY, "start": "10:00", "end": "11:30"}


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


def people(tmp_path: Path, clock: MovableClock) -> tuple[TestClient, TestClient]:
    app = create_app(development_settings(tmp_path), clock)
    first = TestClient(app, follow_redirects=False)
    second = TestClient(app, follow_redirects=False)
    first.get("/test-login", params={"as": "rahim.khan@example.com"})
    second.get("/test-login", params={"as": "sara.jahan@example.com"})
    return first, second


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(NOW)


@pytest.fixture
def rahim(tmp_path: Path, clock: MovableClock) -> TestClient:
    return people(tmp_path, clock)[0]


@pytest.fixture
def both(tmp_path: Path, clock: MovableClock) -> tuple[TestClient, TestClient]:
    return people(tmp_path, clock)


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.slots: list[dict[str, str | None]] = []
        self.options: dict[str, list[str]] = {}
        self.refusals: list[str] = []
        self.links: list[str] = []
        self.forms: list[dict[str, str | None]] = []
        self._select: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if tag == "li" and "data-slot" in found:
            self.slots.append(found)
        if tag == "select":
            self._select = found.get("name")
            self.options.setdefault(self._select or "", [])
        if tag == "option" and self._select is not None:
            self.options[self._select].append(found.get("value") or "")
        if tag == "form":
            self.forms.append(found)
        refusal = found.get("data-refusal")
        if refusal is not None:
            self.refusals.append(refusal)
        href = found.get("href")
        if tag == "a" and href is not None and "data-refusal-link" in found:
            self.links.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag == "select":
            self._select = None


def page_of(text: str) -> Page:
    page = Page()
    page.feed(text)
    return page


def slot_at(text: str, start: str) -> dict[str, str | None]:
    return next(slot for slot in page_of(text).slots if slot["data-slot"] == start)


def room_label(text: str) -> str | None:
    found = re.search(r'data-room-id="mr1"[^>]*aria-label="([^"]*)"', text)
    if found is None:
        found = re.search(r'aria-label="([^"]*)"[^>]*data-room-id="mr1"', text)
    return None if found is None else found.group(1)


def test_the_timeline_offers_a_booking_form_with_every_slot_boundary(rahim: TestClient) -> None:
    text = rahim.get("/meeting-rooms", params={"date": MONDAY}).text
    page = page_of(text)
    assert page.options["start"][0] == "09:00"
    assert page.options["start"][-1] == "17:30"
    assert len(page.options["start"]) == 18
    assert page.options["end"][0] == "09:30"
    assert page.options["end"][-1] == "18:00"
    assert any(form.get("action") == "/rooms/mr1/book" for form in page.forms)
    assert f'name="date" value="{MONDAY}"' in text


def test_the_timeline_shows_the_capacity(rahim: TestClient) -> None:
    assert "Capacity 8" in rahim.get("/meeting-rooms", params={"date": MONDAY}).text


@pytest.mark.parametrize("date", [FRIDAY, DAY_FIFTEEN, "2026-11-28"])
def test_dates_where_booking_is_impossible_offer_no_booking_form(
    rahim: TestClient, date: str
) -> None:
    text = rahim.get("/meeting-rooms", params={"date": date}).text
    assert "/rooms/mr1/book" not in text
    assert f"09:00{DASH}09:30" in text


def test_the_confirmation_page_names_the_room_and_the_time_in_dhaka(rahim: TestClient) -> None:
    response = rahim.get("/rooms/mr1/book", params=BOOK_FIELDS)
    assert response.status_code == 200
    assert "Meeting Room" in response.text
    assert f"Mon 30 Nov, 10:00{DASH}11:30" in response.text
    assert CONFIRM_BUTTON in response.text
    assert page_of(response.text).refusals == []


def test_looking_at_the_confirmation_page_books_nothing(rahim: TestClient) -> None:
    rahim.get("/rooms/mr1/book", params=BOOK_FIELDS)
    assert room_label(rahim.get("/meeting-rooms", params={"date": MONDAY}).text) == (
        "Meeting Room, capacity 8, free"
    )


def test_confirming_books_the_slots_and_returns_to_the_timeline(rahim: TestClient) -> None:
    response = rahim.post("/rooms/mr1/book", data=BOOK_FIELDS)
    assert response.status_code == 303
    assert response.headers["location"] == f"/meeting-rooms?date={MONDAY}"
    text = rahim.get(response.headers["location"]).text
    assert room_label(text) == "Meeting Room, capacity 8, mine"
    for start in ["10:00", "10:30", "11:00"]:
        assert slot_at(text, start)["data-slot-state"] == "mine"
    assert slot_at(text, "09:30")["data-slot-state"] == "free"
    assert slot_at(text, "11:30")["data-slot-state"] == "free"


def test_everyone_else_sees_the_slots_taken_with_initials_and_the_full_name(
    both: tuple[TestClient, TestClient],
) -> None:
    rahim, sara = both
    rahim.post("/rooms/mr1/book", data=BOOK_FIELDS)
    text = sara.get("/meeting-rooms", params={"date": MONDAY}).text
    assert room_label(text) == "Meeting Room, capacity 8, partly booked"
    held = slot_at(text, "10:00")
    assert held["data-slot-state"] == "taken"
    assert "taken by rahim.khan" in (held["aria-label"] or "")
    assert ">RA<" in text
    assert 'data-name="rahim.khan"' in text


def test_the_state_endpoint_shows_partly_booked_and_slot_owners(
    both: tuple[TestClient, TestClient],
) -> None:
    rahim, sara = both
    rahim.post("/rooms/mr1/book", data=BOOK_FIELDS)
    mine = rahim.get("/api/state", params={"date": MONDAY}).json()["spaces"][-1]
    theirs = sara.get("/api/state", params={"date": MONDAY}).json()["spaces"][-1]
    assert mine["state"] == "mine"
    assert theirs["state"] == "partly_booked"
    assert theirs["slots"][2] == {
        "start": "10:00",
        "end": "10:30",
        "state": "taken",
        "owner": {"initials": "RA", "name": "rahim.khan"},
    }
    assert mine["slots"][2]["state"] == "mine"


def test_the_overview_card_says_partly_booked(both: tuple[TestClient, TestClient]) -> None:
    rahim, sara = both
    rahim.post("/rooms/mr1/book", data=BOOK_FIELDS)
    assert "partly booked" in sara.get("/", params={"date": MONDAY}).text
    assert "partly booked" not in rahim.get("/", params={"date": FRIDAY}).text


@pytest.mark.parametrize(
    ("fields", "status", "reason"),
    [
        ({"date": MONDAY, "start": "10:00", "end": "12:30"}, 422, "too_long"),
        ({"date": MONDAY, "start": "10:15", "end": "11:00"}, 422, "invalid_slots"),
        ({"date": MONDAY, "start": "11:00", "end": "10:30"}, 422, "invalid_slots"),
        ({"date": MONDAY, "start": "10:00", "end": "10:00"}, 422, "invalid_slots"),
        ({"date": MONDAY, "start": "08:30", "end": "09:30"}, 422, "invalid_slots"),
        ({"date": MONDAY, "start": "17:30", "end": "18:30"}, 422, "invalid_slots"),
        ({"date": MONDAY, "start": "soon", "end": "later"}, 422, "invalid_slots"),
        ({"date": FRIDAY, "start": "10:00", "end": "11:00"}, 422, "not_work_day"),
        ({"date": DAY_FIFTEEN, "start": "10:00", "end": "11:00"}, 422, "outside_window"),
        ({"date": SUNDAY, "start": "09:00", "end": "10:00"}, 422, "slot_ended"),
    ],
)
def test_refused_bookings_say_why_and_book_nothing(
    rahim: TestClient, fields: dict[str, str], status: int, reason: str
) -> None:
    for response in (
        rahim.post("/rooms/mr1/book", data=fields),
        rahim.get("/rooms/mr1/book", params=fields),
    ):
        assert response.status_code == status
        assert page_of(response.text).refusals == [reason]
        assert page_of(response.text).links
    assert room_label(rahim.get("/meeting-rooms", params={"date": fields["date"]}).text) == (
        "Meeting Room, capacity 8, free"
    )


def test_the_slot_in_progress_can_be_booked_today(rahim: TestClient) -> None:
    fields = {"date": SUNDAY, "start": "10:00", "end": "11:00"}
    assert rahim.post("/rooms/mr1/book", data=fields).status_code == 303


def test_a_missing_field_is_unprocessable(rahim: TestClient) -> None:
    assert rahim.post("/rooms/mr1/book", data={"date": MONDAY}).status_code == 422
    assert rahim.get("/rooms/mr1/book", params={"date": MONDAY}).status_code == 422


def test_overlapping_someone_else_is_refused_as_overlap(
    both: tuple[TestClient, TestClient],
) -> None:
    rahim, sara = both
    rahim.post("/rooms/mr1/book", data=BOOK_FIELDS)
    fields = {"date": MONDAY, "start": "11:00", "end": "12:00"}
    response = sara.post("/rooms/mr1/book", data=fields)
    assert response.status_code == 409
    assert page_of(response.text).refusals == ["overlap"]
    assert "taken" in response.text or "already" in response.text


def test_overlapping_yourself_links_to_my_bookings(rahim: TestClient) -> None:
    rahim.post("/rooms/mr1/book", data=BOOK_FIELDS)
    response = rahim.post(
        "/rooms/mr1/book", data={"date": MONDAY, "start": "11:00", "end": "12:00"}
    )
    assert response.status_code == 409
    assert page_of(response.text).links == ["/my-bookings"]


def test_back_to_back_bookings_are_allowed(both: tuple[TestClient, TestClient]) -> None:
    rahim, sara = both
    assert rahim.post("/rooms/mr1/book", data=BOOK_FIELDS).status_code == 303
    after = {"date": MONDAY, "start": "11:30", "end": "12:30"}
    assert sara.post("/rooms/mr1/book", data=after).status_code == 303


def test_an_unknown_room_is_not_found(rahim: TestClient) -> None:
    assert rahim.get("/rooms/nowhere/book", params=BOOK_FIELDS).status_code == 404
    assert rahim.post("/rooms/nowhere/book", data=BOOK_FIELDS).status_code == 404


def test_the_smoke_test_desk_is_not_a_room(rahim: TestClient) -> None:
    assert rahim.post("/rooms/smoke-d1/book", data=BOOK_FIELDS).status_code == 404


def test_signed_out_visitors_are_sent_to_sign_in(tmp_path: Path, clock: MovableClock) -> None:
    client = TestClient(create_app(development_settings(tmp_path), clock), follow_redirects=False)
    assert client.get("/rooms/mr1/book", params=BOOK_FIELDS).status_code == 303
    assert client.post("/rooms/mr1/book", data=BOOK_FIELDS).status_code == 303


def test_my_bookings_lists_the_room_booking_with_its_times(rahim: TestClient) -> None:
    rahim.post("/rooms/mr1/book", data=BOOK_FIELDS)
    text = rahim.get("/my-bookings").text
    assert "Meeting Room" in text
    assert f"Mon 30 Nov, 10:00{DASH}11:30" in text
    assert 'data-booking-status="upcoming"' in text
    assert "data-cancel-link" in text


def test_cancelling_a_room_booking_frees_the_room_for_everyone(
    both: tuple[TestClient, TestClient],
) -> None:
    rahim, sara = both
    rahim.post("/rooms/mr1/book", data=BOOK_FIELDS)
    booking_id = re.search(r'data-booking-id="(\d+)"', rahim.get("/my-bookings").text)
    assert booking_id is not None
    page = rahim.get(f"/bookings/{booking_id.group(1)}/cancel")
    assert page.status_code == 200
    assert f"Mon 30 Nov, 10:00{DASH}11:30" in page.text
    assert rahim.post(f"/bookings/{booking_id.group(1)}/cancel").status_code == 303
    assert room_label(sara.get("/meeting-rooms", params={"date": MONDAY}).text) == (
        "Meeting Room, capacity 8, free"
    )
    assert "Cancelled by you" in rahim.get("/my-bookings").text


def test_cancelling_a_started_room_booking_says_all_of_it_is_cancelled(
    rahim: TestClient, clock: MovableClock
) -> None:
    rahim.post("/rooms/mr1/book", data={"date": SUNDAY, "start": "10:00", "end": "12:00"})
    clock.instant = dt.datetime(2026, 11, 29, 10, 45, tzinfo=DHAKA)
    booking_id = re.search(r'data-booking-id="(\d+)"', rahim.get("/my-bookings").text)
    assert booking_id is not None
    page = rahim.get(f"/bookings/{booking_id.group(1)}/cancel")
    assert "already started" in page.text
    assert rahim.post(f"/bookings/{booking_id.group(1)}/cancel").status_code == 303
    assert room_label(rahim.get("/meeting-rooms", params={"date": SUNDAY}).text) == (
        "Meeting Room, capacity 8, free"
    )


def test_only_the_owner_can_cancel_a_room_booking(both: tuple[TestClient, TestClient]) -> None:
    rahim, sara = both
    rahim.post("/rooms/mr1/book", data=BOOK_FIELDS)
    booking_id = re.search(r'data-booking-id="(\d+)"', rahim.get("/my-bookings").text)
    assert booking_id is not None
    response = sara.post(f"/bookings/{booking_id.group(1)}/cancel")
    assert response.status_code == 403
    assert room_label(sara.get("/meeting-rooms", params={"date": MONDAY}).text) == (
        "Meeting Room, capacity 8, partly booked"
    )
