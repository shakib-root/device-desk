import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule

from devicedesk.booking import (
    Bookings,
    DayState,
    DeskView,
    RoomView,
    SpaceState,
    office_today,
)
from devicedesk.identity import Actor, Admin, Member, SmokePrincipal
from devicedesk.layout import Layout, load_layout

DHAKA = ZoneInfo("Asia/Dhaka")
MEMBER = Member(member_id="oid-rk", email="rk@example.test", display_name="Rafi Karim")
ADMIN = Admin(member_id="oid-boss", email="boss@example.test", display_name="Boss")
ACTORS: tuple[Actor, ...] = (MEMBER, ADMIN, SmokePrincipal())


@dataclass
class FixedClock:
    instant: datetime

    def now(self) -> datetime:
        return self.instant


def dhaka(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> FixedClock:
    return FixedClock(datetime(year, month, day, hour, minute, tzinfo=DHAKA).astimezone(UTC))


@pytest.fixture
def bookings(tmp_path: Path) -> Iterator[Bookings]:
    opened = Bookings.open(tmp_path / "devicedesk.sqlite3", load_layout())
    yield opened
    opened.close()


def test_state_lists_every_visible_space_once_and_all_are_free(bookings: Bookings) -> None:
    clock = dhaka(2026, 11, 29)

    state = bookings.state_for_date(MEMBER, date(2026, 11, 29), clock)

    assert [space.id for space in state.spaces] == (
        [f"a1-d{n}" for n in range(1, 11)] + [f"a2-d{n}" for n in range(1, 8)] + ["mr1"]
    )
    assert {space.state for space in state.spaces} == {SpaceState.FREE}


def test_desks_carry_their_area_and_label(bookings: Bookings) -> None:
    state = bookings.state_for_date(MEMBER, date(2026, 11, 29), dhaka(2026, 11, 29))

    desk = next(space for space in state.spaces if space.id == "a2-d6")

    assert isinstance(desk, DeskView)
    assert (desk.area_id, desk.label, desk.owner) == ("square-room", "Desk 6", None)


def test_the_meeting_room_has_capacity_and_eighteen_half_hour_slots(bookings: Bookings) -> None:
    state = bookings.state_for_date(MEMBER, date(2026, 11, 29), dhaka(2026, 11, 29))

    room = next(space for space in state.spaces if space.id == "mr1")

    assert isinstance(room, RoomView)
    assert room.capacity == 8
    assert len(room.slots) == 18
    assert room.slots[0].start == time(9, 0)
    assert room.slots[0].end == time(9, 30)
    assert room.slots[-1].start == time(17, 30)
    assert room.slots[-1].end == time(18, 0)
    assert {slot.state for slot in room.slots} == {SpaceState.FREE}


def test_reopening_an_existing_database_keeps_working(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "devicedesk.sqlite3"
    Bookings.open(path, load_layout()).close()

    reopened = Bookings.open(path, load_layout())
    state = reopened.state_for_date(MEMBER, date(2026, 11, 29), dhaka(2026, 11, 29))
    reopened.close()

    assert len(state.spaces) == 18


def test_state_names_are_the_agreed_words() -> None:
    assert [state.value for state in SpaceState] == [
        "free",
        "mine",
        "taken",
        "partly_booked",
        "blocked",
    ]


def test_the_smoke_test_desk_is_never_listed(bookings: Bookings) -> None:
    layout = load_layout()

    for actor in ACTORS:
        state = bookings.state_for_date(actor, date(2026, 11, 29), dhaka(2026, 11, 29))

        assert layout.smoke_test_desk.id not in [space.id for space in state.spaces]


@pytest.mark.parametrize(
    ("target", "readonly"),
    [
        (date(2026, 11, 28), True),
        (date(2026, 11, 29), False),
        (date(2026, 12, 13), False),
        (date(2026, 12, 14), True),
    ],
)
def test_dates_outside_the_booking_window_are_read_only(
    bookings: Bookings, target: date, readonly: bool
) -> None:
    state = bookings.state_for_date(MEMBER, target, dhaka(2026, 11, 29))

    assert state.readonly is readonly
    assert state.date == target


def test_today_is_the_dhaka_date_not_the_utc_date() -> None:
    late_evening_utc = FixedClock(datetime(2026, 11, 29, 20, 30, tzinfo=UTC))

    assert office_today(late_evening_utc) == date(2026, 11, 30)


def test_the_booking_window_turns_over_at_dhaka_midnight(bookings: Bookings) -> None:
    just_before = FixedClock(datetime(2026, 11, 29, 17, 59, tzinfo=UTC))
    just_after = FixedClock(datetime(2026, 11, 29, 18, 0, tzinfo=UTC))
    target = date(2026, 11, 29)

    assert not bookings.state_for_date(MEMBER, target, just_before).readonly
    assert bookings.state_for_date(MEMBER, target, just_after).readonly


class StateOfEverySpace(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.layout: Layout = load_layout()
        self.directory = tempfile.TemporaryDirectory()
        self.bookings = Bookings.open(Path(self.directory.name) / "devicedesk.sqlite3", self.layout)
        self.clock = dhaka(2026, 11, 29, 9, 0)
        self.last_looked: tuple[DayState, date, datetime] | None = None

    def teardown(self) -> None:
        self.bookings.close()
        self.directory.cleanup()

    @initialize()
    def start_of_day(self) -> None:
        self.clock.instant = dhaka(2026, 11, 29, 9, 0).instant

    @rule(minutes=st.integers(min_value=0, max_value=3 * 24 * 60))
    def time_passes(self, minutes: int) -> None:
        self.clock.instant += timedelta(minutes=minutes)

    @rule(actor=st.sampled_from(ACTORS), offset=st.integers(min_value=-20, max_value=40))
    def look_at_a_date(self, actor: Actor, offset: int) -> None:
        target = office_today(self.clock) + timedelta(days=offset)
        state = self.bookings.state_for_date(actor, target, self.clock)
        self.last_looked = (state, target, self.clock.instant)

    @invariant()
    def lists_exactly_the_layouts_visible_spaces_in_order(self) -> None:
        if self.last_looked is None:
            return
        state, _, _ = self.last_looked
        expected = [desk.id for desk in self.layout.visible_desks()] + [
            room.id for room in self.layout.meeting_rooms
        ]
        assert [space.id for space in state.spaces] == expected
        assert self.layout.smoke_test_desk.id not in [space.id for space in state.spaces]

    @invariant()
    def read_only_exactly_outside_the_booking_window(self) -> None:
        if self.last_looked is None:
            return
        state, target, instant = self.last_looked
        today = instant.astimezone(DHAKA).date()
        assert state.date == target
        assert state.readonly == (not today <= target <= today + timedelta(days=14))

    @invariant()
    def rooms_are_the_only_partly_booked_spaces_and_slots_tile_the_day(self) -> None:
        if self.last_looked is None:
            return
        state, _, _ = self.last_looked
        for space in state.spaces:
            if isinstance(space, DeskView):
                assert space.state is not SpaceState.PARTLY_BOOKED
            else:
                assert space.slots[0].start == time(9, 0)
                assert space.slots[-1].end == time(18, 0)
                for earlier, later in zip(space.slots, space.slots[1:], strict=False):
                    assert earlier.end == later.start

    @invariant()
    def nothing_is_booked_or_blocked_while_no_booking_or_block_can_exist(self) -> None:
        if self.last_looked is None:
            return
        state, _, _ = self.last_looked
        assert {space.state for space in state.spaces} == {SpaceState.FREE}


StateOfEverySpace.TestCase.settings = settings(
    max_examples=40, stateful_step_count=25, deadline=None
)
TestStateOfEverySpace = StateOfEverySpace.TestCase
