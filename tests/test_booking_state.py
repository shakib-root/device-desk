import datetime as dt
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule

from devicedesk.booking import (
    Bookings,
    Clock,
    DeskState,
    Reason,
    Refusal,
    RoomState,
    SpaceState,
    State,
)
from devicedesk.identity import Actor, Admin, Member, SmokePrincipal
from devicedesk.layout import Layout, load_layout

DHAKA = dt.timezone(dt.timedelta(hours=6))
MEMBER = Member(id="oid-1", email="rk@example.com", name="R K")
OTHER_MEMBER = Member(id="oid-2", email="sj@example.com", name="S J")
ADMIN = Admin(id="oid-3", email="boss@example.com", name="The Boss")
SMOKE = SmokePrincipal()
READERS: tuple[Actor, ...] = (MEMBER, OTHER_MEMBER, ADMIN)
EVERY_ACTOR: tuple[Actor, ...] = (*READERS, SMOKE)


def at(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> dt.datetime:
    return dt.datetime(year, month, day, hour, minute, tzinfo=DHAKA)


def fixed(instant: dt.datetime) -> Clock:
    return lambda: instant


@pytest.fixture
def layout() -> Layout:
    return load_layout()


@pytest.fixture
def bookings(tmp_path: Path, layout: Layout) -> Bookings:
    return Bookings(tmp_path / "devicedesk.sqlite3", layout)


def read(bookings: Bookings, actor: Actor, date: dt.date, now: dt.datetime) -> State:
    result = bookings.state_for_date(actor, date, fixed(now))
    assert isinstance(result, State)
    return result


def test_opening_creates_the_database_file(tmp_path: Path, layout: Layout) -> None:
    path = tmp_path / "devicedesk.sqlite3"
    Bookings(path, layout)
    assert path.exists()


def test_every_space_is_free(bookings: Bookings) -> None:
    state = read(bookings, MEMBER, dt.date(2026, 11, 29), at(2026, 11, 29))
    assert {space.state for space in state.spaces} == {SpaceState.FREE}


def test_state_lists_every_visible_space_in_layout_order(
    bookings: Bookings, layout: Layout
) -> None:
    state = read(bookings, MEMBER, dt.date(2026, 11, 29), at(2026, 11, 29))
    assert tuple(space.id for space in state.spaces) == layout.visible_space_ids


def test_desks_carry_their_area_and_label(bookings: Bookings) -> None:
    state = read(bookings, MEMBER, dt.date(2026, 11, 29), at(2026, 11, 29))
    desks = {space.id: space for space in state.spaces if isinstance(space, DeskState)}
    assert desks["a1-d3"].area == "hall"
    assert desks["a1-d3"].label == "Desk 3"
    assert desks["a2-d7"].area == "square-room"
    assert desks["a1-d3"].owner is None


def test_meeting_room_lists_eighteen_free_slots_from_nine_to_six(bookings: Bookings) -> None:
    state = read(bookings, MEMBER, dt.date(2026, 11, 29), at(2026, 11, 29))
    rooms = [space for space in state.spaces if isinstance(space, RoomState)]
    assert [room.id for room in rooms] == ["mr1"]
    slots = rooms[0].slots
    assert rooms[0].capacity == 8
    assert len(slots) == 18
    assert slots[0].start == dt.time(9, 0)
    assert slots[0].end == dt.time(9, 30)
    assert slots[-1].start == dt.time(17, 30)
    assert slots[-1].end == dt.time(18, 0)
    assert {slot.state for slot in slots} == {SpaceState.FREE}


def test_smoke_test_desk_is_never_listed(bookings: Bookings, layout: Layout) -> None:
    for actor in READERS:
        state = read(bookings, actor, dt.date(2026, 11, 29), at(2026, 11, 29))
        assert layout.smoke_test_desk.id not in {space.id for space in state.spaces}


def test_today_is_inside_the_booking_window(bookings: Bookings) -> None:
    now = at(2026, 11, 29)
    assert read(bookings, MEMBER, dt.date(2026, 11, 29), now).readonly is False


def test_fourteen_days_ahead_is_inside_the_booking_window(bookings: Bookings) -> None:
    now = at(2026, 11, 29)
    assert read(bookings, MEMBER, dt.date(2026, 12, 13), now).readonly is False


def test_fifteen_days_ahead_is_read_only(bookings: Bookings) -> None:
    now = at(2026, 11, 29)
    assert read(bookings, MEMBER, dt.date(2026, 12, 14), now).readonly is True


def test_yesterday_is_read_only(bookings: Bookings) -> None:
    now = at(2026, 11, 29)
    assert read(bookings, MEMBER, dt.date(2026, 11, 28), now).readonly is True


def test_today_is_the_date_in_dhaka_not_in_utc(bookings: Bookings) -> None:
    just_after_dhaka_midnight = dt.datetime(2026, 11, 28, 18, 30, tzinfo=dt.UTC)
    state = read(bookings, MEMBER, dt.date(2026, 11, 29), just_after_dhaka_midnight)
    assert state.readonly is False
    yesterday = read(bookings, MEMBER, dt.date(2026, 11, 28), just_after_dhaka_midnight)
    assert yesterday.readonly is True


def test_state_carries_the_requested_date(bookings: Bookings) -> None:
    state = read(bookings, MEMBER, dt.date(2026, 12, 1), at(2026, 11, 29))
    assert state.date == dt.date(2026, 12, 1)


def test_smoke_principal_cannot_read_state(bookings: Bookings) -> None:
    result = bookings.state_for_date(SMOKE, dt.date(2026, 11, 29), fixed(at(2026, 11, 29)))
    assert result == Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)


def test_a_clock_without_a_time_zone_is_refused(bookings: Bookings) -> None:
    naive = dt.datetime.fromisoformat("2026-11-29T12:00:00")
    with pytest.raises(ValueError, match="time zone"):
        bookings.state_for_date(MEMBER, dt.date(2026, 11, 29), fixed(naive))


def test_json_state_has_the_agreed_shape(bookings: Bookings) -> None:
    state = read(bookings, MEMBER, dt.date(2026, 11, 29), at(2026, 11, 29))
    payload: dict[str, Any] = json.loads(json.dumps(state.to_json()))
    assert payload["date"] == "2026-11-29"
    assert payload["readonly"] is False
    spaces = payload["spaces"]
    assert spaces[0] == {
        "id": "a1-d1",
        "kind": "desk",
        "area": "hall",
        "label": "Desk 1",
        "state": "free",
        "owner": None,
    }
    room = spaces[-1]
    assert room["id"] == "mr1"
    assert room["kind"] == "room"
    assert room["capacity"] == 8
    assert room["state"] == "free"
    assert room["slots"][0] == {"start": "09:00", "end": "09:30", "state": "free", "owner": None}


class BookingStateMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.directory = Path(tempfile.mkdtemp())
        self.layout = load_layout()
        self.bookings = Bookings(self.directory / "devicedesk.sqlite3", self.layout)
        self.now = at(2026, 11, 29)
        self.looked_at = dt.date(2026, 11, 29)

    def teardown(self) -> None:
        shutil.rmtree(self.directory, ignore_errors=True)

    def clock(self) -> dt.datetime:
        return self.now

    @initialize()
    def start_of_the_world(self) -> None:
        self.now = at(2026, 11, 29)

    @rule(
        hours=st.integers(min_value=0, max_value=24 * 40),
        minutes=st.sampled_from([0, 15, 30, 45]),
    )
    def move_the_clock(self, hours: int, minutes: int) -> None:
        self.now = at(2026, 11, 1) + dt.timedelta(hours=hours, minutes=minutes)

    @rule(offset=st.integers(min_value=-20, max_value=40), actor=st.sampled_from(EVERY_ACTOR))
    def read_a_date(self, offset: int, actor: Actor) -> None:
        self.looked_at = self.now.astimezone(DHAKA).date() + dt.timedelta(days=offset)
        result = self.bookings.state_for_date(actor, self.looked_at, self.clock)
        if isinstance(actor, SmokePrincipal):
            assert result == Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        else:
            assert isinstance(result, State)

    @invariant()
    def the_smoke_principal_is_always_refused(self) -> None:
        result = self.bookings.state_for_date(SMOKE, self.looked_at, self.clock)
        assert result == Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)

    @invariant()
    def members_and_admins_see_the_same_visible_spaces(self) -> None:
        for actor in READERS:
            result = self.bookings.state_for_date(actor, self.looked_at, self.clock)
            assert isinstance(result, State)
            assert tuple(space.id for space in result.spaces) == self.layout.visible_space_ids
            assert self.layout.smoke_test_desk.id not in {space.id for space in result.spaces}

    @invariant()
    def readonly_means_outside_the_booking_window(self) -> None:
        today = self.now.astimezone(DHAKA).date()
        result = self.bookings.state_for_date(MEMBER, self.looked_at, self.clock)
        assert isinstance(result, State)
        inside = today <= self.looked_at <= today + dt.timedelta(days=14)
        assert result.readonly is not inside

    @invariant()
    def every_space_is_free_until_bookings_exist(self) -> None:
        result = self.bookings.state_for_date(MEMBER, self.looked_at, self.clock)
        assert isinstance(result, State)
        assert {space.state for space in result.spaces} == {SpaceState.FREE}


BookingStateMachine.TestCase.settings = settings(
    max_examples=40, stateful_step_count=25, deadline=None
)
TestBookingState = BookingStateMachine.TestCase
