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
TUESDAY = "2026-12-01"
WEDNESDAY = "2026-12-02"
SLOT = {"start": "10:00", "end": "11:00"}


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
        self.blocks: list[dict[str, str | None]] = []
        self.affected: list[str] = []
        self.reasons: list[str] = []
        self.forms: list[str] = []
        self.counts: list[str] = []
        self.scopes: list[str] = []
        self.buttons: list[str] = []
        self.states: dict[str, str] = {}
        self.slots: set[str] = set()
        self.options: list[str] = []
        self.book_links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if "data-block-id" in found:
            self.blocks.append(found)
        if "data-affected-booking-id" in found:
            self.affected.append(found["data-affected-booking-id"] or "")
        if "data-refusal" in found:
            self.reasons.append(found["data-refusal"] or "")
        if tag == "form":
            self.forms.append(found.get("action") or "")
        if "data-block-count" in found:
            self.counts.append(found["data-block-count"] or "")
        if "data-block-scope" in found and "data-block-id" not in found:
            self.scopes.append(found["data-block-scope"] or "")
        space = found.get("data-desk-id") or found.get("data-room-id")
        if space is not None:
            self.states[space] = (found.get("class") or "").removeprefix("space space-")
        if "data-slot-state" in found:
            self.slots.add(found["data-slot-state"] or "")
        if tag == "option":
            self.options.append(found.get("value") or "")
        if tag == "a" and "book-link" in (found.get("class") or ""):
            self.book_links.append(found.get("href") or "")

    def handle_data(self, data: str) -> None:
        if data.strip() in {"Confirm Block", "Lift"}:
            self.buttons.append(data.strip())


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


def block(
    admin: TestClient, scope: str, first: str = MONDAY, last: str = TUESDAY
) -> dict[str, str]:
    return {"scope": scope, "from": first, "to": last}


def booking_id_of(client: TestClient, date: str) -> str:
    (entry,) = [
        entry
        for entry in read_bookings(client.get("/my-bookings").text)
        if entry["data-date"] == date
    ]
    return entry["data-booking-id"] or ""


class Bookings(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if "data-booking-id" in found:
            self.found.append(found)


def read_bookings(text: str) -> list[dict[str, str | None]]:
    parser = Bookings()
    parser.feed(text)
    return parser.found


def test_the_admin_page_offers_a_block_form_and_says_when_nothing_is_blocked(
    office: Office,
) -> None:
    page = office.person("admin").get("/admin").text
    found = read(page)
    assert found.blocks == []
    assert "No active Blocks" in page
    assert "/admin/blocks/new" in found.forms
    assert {"office", "a1-d3", "a2-d7", "mr1"} <= set(found.options)
    assert "smoke-d1" not in found.options


def test_the_preview_lists_what_would_be_cancelled_and_cancels_nothing(office: Office) -> None:
    rahim = office.person("rahim.khan@example.com")
    rahim.post("/desks/a1-d3/book", data={"date": MONDAY})
    sara = office.person("sara.jahan@example.com")
    sara.post("/desks/a1-d4/book", data={"date": MONDAY})
    admin = office.person("admin")
    response = admin.get("/admin/blocks/new", params=block(admin, "a1-d3"))
    assert response.status_code == 200
    found = read(response.text)
    assert found.counts == ["1"]
    assert found.scopes == ["a1-d3"]
    assert len(found.affected) == 1
    assert "rahim.khan" in response.text
    assert "Hall, Desk 3" in response.text
    assert "1 Booking will be cancelled" in response.text
    assert "Confirm Block" in found.buttons
    assert read(rahim.get("/my-bookings").text).blocks == []
    (entry,) = read_bookings(rahim.get("/my-bookings").text)
    assert entry["data-booking-status"] == "upcoming"
    assert read(admin.get("/admin").text).blocks == []


def test_the_preview_of_an_empty_block_says_no_bookings_are_affected(office: Office) -> None:
    admin = office.person("admin")
    page = admin.get("/admin/blocks/new", params=block(admin, "office")).text
    assert read(page).counts == ["0"]
    assert "No Bookings are affected" in page


def test_confirming_creates_the_block_cancels_bookings_and_lists_it(office: Office) -> None:
    rahim = office.person("rahim.khan@example.com")
    rahim.post("/desks/a1-d3/book", data={"date": MONDAY})
    admin = office.person("admin")
    response = admin.post("/admin/blocks", data=block(admin, "a1-d3", MONDAY, WEDNESDAY))
    assert response.status_code == 303
    assert response.headers["location"] == f"/admin?date={MONDAY}"
    (listed,) = read(admin.get("/admin").text).blocks
    assert listed["data-block-scope"] == "a1-d3"
    assert listed["data-from"] == MONDAY
    assert listed["data-to"] == WEDNESDAY
    (entry,) = read_bookings(rahim.get("/my-bookings").text)
    assert entry["data-booking-status"] == "cancelled"
    assert "Cancelled by admin" in rahim.get("/my-bookings").text


def test_a_blocked_desk_shows_blocked_has_no_book_link_and_refuses_booking(
    office: Office,
) -> None:
    admin = office.person("admin")
    admin.post("/admin/blocks", data=block(admin, "a1-d3", MONDAY, MONDAY))
    sara = office.person("sara.jahan@example.com")
    page = sara.get("/areas/hall", params={"date": MONDAY})
    found = read(page.text)
    assert found.states["a1-d3"] == "blocked"
    assert found.states["a1-d4"] == "free"
    assert "Hall, Desk 3, blocked" in page.text
    assert not any("a1-d3" in link for link in found.book_links)
    refused = sara.post("/desks/a1-d3/book", data={"date": MONDAY})
    assert refused.status_code == 409
    assert read(refused.text).reasons == ["blocked"]
    assert "blocked" in refused.text
    looked = sara.get("/desks/a1-d3/book", params={"date": MONDAY})
    assert looked.status_code == 409
    assert read(looked.text).reasons == ["blocked"]
    assert read_bookings(sara.get("/my-bookings").text) == []


def test_a_blocked_room_shows_blocked_with_no_booking_form(office: Office) -> None:
    admin = office.person("admin")
    admin.post("/admin/blocks", data=block(admin, "mr1", MONDAY, MONDAY))
    sara = office.person("sara.jahan@example.com")
    page = sara.get("/meeting-rooms", params={"date": MONDAY})
    found = read(page.text)
    assert found.states["mr1"] == "blocked"
    assert found.slots == {"blocked"}
    assert "room-form" not in page.text
    refused = sara.post("/rooms/mr1/book", data={"date": MONDAY, **SLOT})
    assert refused.status_code == 409
    assert read(refused.text).reasons == ["blocked"]
    looked = sara.get("/rooms/mr1/book", params={"date": MONDAY, **SLOT})
    assert read(looked.text).reasons == ["blocked"]


def test_an_office_block_blocks_every_space_in_the_state_endpoint(office: Office) -> None:
    admin = office.person("admin")
    admin.post("/admin/blocks", data=block(admin, "office", MONDAY, MONDAY))
    state = (
        office.person("sara.jahan@example.com").get("/api/state", params={"date": MONDAY}).json()
    )
    assert {space["state"] for space in state["spaces"]} == {"blocked"}
    assert len(state["spaces"]) == 18
    clear = office.person("sara.jahan@example.com").get("/api/state", params={"date": TUESDAY})
    assert {space["state"] for space in clear.json()["spaces"]} == {"free"}


def test_lifting_a_block_frees_the_space_and_keeps_cancelled_bookings_cancelled(
    office: Office,
) -> None:
    rahim = office.person("rahim.khan@example.com")
    rahim.post("/desks/a1-d3/book", data={"date": MONDAY})
    admin = office.person("admin")
    admin.post("/admin/blocks", data=block(admin, "a1-d3", MONDAY, TUESDAY))
    (listed,) = read(admin.get("/admin").text).blocks
    lifted = admin.post(f"/admin/blocks/{listed['data-block-id']}/lift")
    assert lifted.status_code == 303
    assert lifted.headers["location"] == "/admin"
    assert read(admin.get("/admin").text).blocks == []
    (entry,) = read_bookings(rahim.get("/my-bookings").text)
    assert entry["data-booking-status"] == "cancelled"
    assert rahim.post("/desks/a1-d3/book", data={"date": MONDAY}).status_code == 303
    again = admin.post(f"/admin/blocks/{listed['data-block-id']}/lift")
    assert again.status_code == 409
    assert read(again.text).reasons == ["already_lifted"]


def test_lifting_an_unknown_block_is_refused(office: Office) -> None:
    refused = office.person("admin").post("/admin/blocks/99/lift")
    assert refused.status_code == 404
    assert read(refused.text).reasons == ["unknown_block"]


@pytest.mark.parametrize(
    ("fields", "status", "reason"),
    [
        ({"scope": "a1-d3", "from": TUESDAY, "to": MONDAY}, 422, "invalid_range"),
        ({"scope": "a1-d3", "from": "2026-11-28", "to": MONDAY}, 422, "block_starts_in_the_past"),
        ({"scope": "smoke-d1", "from": MONDAY, "to": MONDAY}, 404, "unknown_space"),
        ({"scope": "nowhere", "from": MONDAY, "to": MONDAY}, 404, "unknown_space"),
    ],
)
def test_a_bad_block_is_refused_with_what_to_do_next(
    office: Office, fields: dict[str, str], status: int, reason: str
) -> None:
    admin = office.person("admin")
    previewed = admin.get("/admin/blocks/new", params=fields)
    assert previewed.status_code == status
    assert read(previewed.text).reasons == [reason]
    created = admin.post("/admin/blocks", data=fields)
    assert created.status_code == status
    assert read(created.text).reasons == [reason]
    assert read(admin.get("/admin").text).blocks == []


def test_a_post_without_the_fields_is_a_client_error(office: Office) -> None:
    assert office.person("admin").post("/admin/blocks", data={"scope": "a1-d3"}).status_code == 422


def test_members_cannot_preview_create_or_lift_blocks(office: Office) -> None:
    admin = office.person("admin")
    admin.post("/admin/blocks", data=block(admin, "a1-d4"))
    rahim = office.person("rahim.khan@example.com")
    fields = block(rahim, "a1-d3")
    for response in (
        rahim.get("/admin/blocks/new", params=fields),
        rahim.post("/admin/blocks", data=fields),
        rahim.post("/admin/blocks/1/lift"),
    ):
        assert response.status_code == 403
        assert read(response.text).reasons == ["not_admin"]
    assert rahim.get("/api/state", params={"date": MONDAY}).json()["spaces"][2]["state"] == "free"
    assert len(read(admin.get("/admin").text).blocks) == 1


def test_signed_out_visitors_are_sent_to_sign_in(office: Office) -> None:
    visitor = TestClient(office.app, follow_redirects=False)
    for response in (
        visitor.get("/admin/blocks/new", params={"scope": "a1-d3", "from": MONDAY, "to": MONDAY}),
        visitor.post("/admin/blocks", data={"scope": "a1-d3", "from": MONDAY, "to": MONDAY}),
        visitor.post("/admin/blocks/1/lift"),
    ):
        assert response.status_code == 303
        assert response.headers["location"].startswith("/login")


def test_the_admin_page_hides_blocks_from_members(office: Office) -> None:
    office.person("admin").post(
        "/admin/blocks", data={"scope": "a1-d3", "from": MONDAY, "to": MONDAY}
    )
    page = office.person("rahim.khan@example.com").get("/admin")
    assert page.status_code == 403
    assert read(page.text).blocks == []
    assert not re.search(r"Lift", page.text)


def test_an_ended_block_drops_off_the_admin_list(office: Office) -> None:
    admin = office.person("admin")
    admin.post("/admin/blocks", data=block(admin, "a1-d3", SUNDAY, SUNDAY))
    admin.post("/admin/blocks", data=block(admin, "a1-d4", MONDAY, TUESDAY))
    office.now = dt.datetime(2026, 11, 30, 9, 0, tzinfo=DHAKA)
    scopes = [listed["data-block-scope"] for listed in read(admin.get("/admin").text).blocks]
    assert scopes == ["a1-d4"]
