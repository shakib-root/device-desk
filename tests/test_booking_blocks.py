import datetime as dt
import shutil
import tempfile
from pathlib import Path

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from devicedesk.booking import (
    OFFICE_SCOPE,
    AffectedBooking,
    Block,
    BlockPreview,
    Bookings,
    BookingStatus,
    Canceller,
    Clock,
    DeskBooking,
    DeskState,
    Reason,
    Refusal,
    RoomBooking,
    RoomState,
    SlotRange,
    SpaceState,
    State,
    slot_starting_at,
)
from devicedesk.identity import Actor, Admin, Member, SmokePrincipal
from devicedesk.layout import Layout, load_layout

DHAKA = dt.timezone(dt.timedelta(hours=6))
MEMBER = Member(id="oid-1", email="rk@example.com", name="Rahim Khan")
OTHER_MEMBER = Member(id="oid-2", email="sj@example.com", name="Sara Jahan")
ADMIN = Admin(id="oid-3", email="boss@example.com", name="The Boss")
SMOKE = SmokePrincipal()
PEOPLE: tuple[Member | Admin, ...] = (MEMBER, OTHER_MEMBER, ADMIN)
EVERY_ACTOR: tuple[Actor, ...] = (*PEOPLE, SMOKE)
SUNDAY = dt.date(2026, 11, 29)
MONDAY = dt.date(2026, 11, 30)
TUESDAY = dt.date(2026, 12, 1)
WEDNESDAY = dt.date(2026, 12, 2)
THURSDAY = dt.date(2026, 12, 3)
FRIDAY = dt.date(2026, 12, 4)
HALL_DESK = "a1-d3"
OTHER_DESK = "a1-d4"
SQUARE_DESK = "a2-d1"
SMOKE_DESK = "smoke-d1"
ROOM = "mr1"


def at(date: dt.date, hour: int = 12, minute: int = 0) -> dt.datetime:
    return dt.datetime.combine(date, dt.time(hour, minute), tzinfo=DHAKA)


def fixed(instant: dt.datetime) -> Clock:
    return lambda: instant


SUNDAY_NOON = fixed(at(SUNDAY))
MONDAY_MORNING = fixed(at(MONDAY, 9))


@pytest.fixture
def layout() -> Layout:
    return load_layout()


@pytest.fixture
def bookings(tmp_path: Path, layout: Layout) -> Bookings:
    return Bookings(tmp_path / "devicedesk.sqlite3", layout)


def desk_booked(bookings: Bookings, actor: Actor, desk: str, date: dt.date) -> DeskBooking:
    result = bookings.book_desk(actor, desk, date, SUNDAY_NOON)
    assert isinstance(result, DeskBooking), result
    return result


def slots_between(first: dt.time, last: dt.time) -> SlotRange:
    start = slot_starting_at(first)
    end = slot_starting_at(last)
    assert start is not None
    assert end is not None
    return SlotRange(start, end)


def room_booked(
    bookings: Bookings, actor: Actor, date: dt.date, first: dt.time, last: dt.time
) -> RoomBooking:
    result = bookings.book_room(actor, ROOM, date, slots_between(first, last), SUNDAY_NOON)
    assert isinstance(result, RoomBooking), result
    return result


def blocked(
    bookings: Bookings,
    scope: str,
    first: dt.date,
    last: dt.date,
    clock: Clock = SUNDAY_NOON,
    *,
    actor: Actor = ADMIN,
) -> Block:
    result = bookings.create_block(actor, scope, first, last, clock)
    assert isinstance(result, Block), result
    return result


def state_of(bookings: Bookings, date: dt.date, viewer: Actor = MEMBER) -> State:
    result = bookings.state_for_date(viewer, date, SUNDAY_NOON)
    assert isinstance(result, State), result
    return result


def state_of_space(bookings: Bookings, space_id: str, date: dt.date) -> SpaceState:
    return next(space for space in state_of(bookings, date).spaces if space.id == space_id).state


def status_of(bookings: Bookings, actor: Actor, booking_id: int) -> BookingStatus:
    listed = bookings.list_bookings(actor, SUNDAY_NOON)
    assert not isinstance(listed, Refusal)
    return next(booking.status for booking in listed if booking.id == booking_id)


def cancelled_by_of(bookings: Bookings, actor: Actor, booking_id: int) -> Canceller | None:
    listed = bookings.list_bookings(actor, SUNDAY_NOON)
    assert not isinstance(listed, Refusal)
    return next(booking.cancelled_by for booking in listed if booking.id == booking_id)


def previewed(
    bookings: Bookings, scope: str, first: dt.date, last: dt.date, clock: Clock = SUNDAY_NOON
) -> BlockPreview:
    result = bookings.preview_block(ADMIN, scope, first, last, clock)
    assert isinstance(result, BlockPreview), result
    return result


def test_a_preview_lists_the_bookings_a_block_would_cancel_and_cancels_nothing(
    bookings: Bookings,
) -> None:
    desk = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    room = room_booked(bookings, OTHER_MEMBER, TUESDAY, dt.time(10), dt.time(10, 30))
    desk_booked(bookings, OTHER_MEMBER, OTHER_DESK, MONDAY)
    preview = previewed(bookings, HALL_DESK, MONDAY, WEDNESDAY)
    assert preview.scope == HALL_DESK
    assert (preview.from_date, preview.to_date) == (MONDAY, WEDNESDAY)
    assert [booking.booking_id for booking in preview.affected] == [desk.id]
    wide = previewed(bookings, OFFICE_SCOPE, MONDAY, WEDNESDAY)
    assert [booking.booking_id for booking in wide.affected] == [desk.id, desk.id + 2, room.id]
    assert status_of(bookings, MEMBER, desk.id) is BookingStatus.ACTIVE
    assert bookings.active_blocks(ADMIN, SUNDAY_NOON) == ()


def test_a_preview_names_who_holds_what_and_when(bookings: Bookings) -> None:
    desk = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    room = room_booked(bookings, OTHER_MEMBER, MONDAY, dt.time(10), dt.time(10, 30))
    first, second = previewed(bookings, OFFICE_SCOPE, MONDAY, MONDAY).affected
    assert first == AffectedBooking(
        desk.id, HALL_DESK, "Rahim Khan", "rk@example.com", MONDAY, "all day"
    )
    assert second == AffectedBooking(
        room.id, ROOM, "Sara Jahan", "sj@example.com", MONDAY, f"10:00{chr(0x2013)}11:00"
    )


def test_creating_a_block_cancels_every_booking_it_overlaps_as_cancelled_by_admin(
    bookings: Bookings,
) -> None:
    desk = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    later_desk = desk_booked(bookings, MEMBER, HALL_DESK, WEDNESDAY)
    outside = desk_booked(bookings, MEMBER, HALL_DESK, THURSDAY)
    elsewhere = desk_booked(bookings, OTHER_MEMBER, OTHER_DESK, MONDAY)
    block = blocked(bookings, HALL_DESK, MONDAY, WEDNESDAY)
    assert block.scope == HALL_DESK
    assert (block.from_date, block.to_date) == (MONDAY, WEDNESDAY)
    assert block.created_by == ADMIN.id
    for cancelled in (desk, later_desk):
        assert status_of(bookings, MEMBER, cancelled.id) is BookingStatus.CANCELLED
        assert cancelled_by_of(bookings, MEMBER, cancelled.id) is Canceller.ADMIN
    assert status_of(bookings, MEMBER, outside.id) is BookingStatus.ACTIVE
    assert status_of(bookings, OTHER_MEMBER, elsewhere.id) is BookingStatus.ACTIVE


def test_a_block_over_a_room_cancels_its_room_bookings(bookings: Bookings) -> None:
    room = room_booked(bookings, MEMBER, MONDAY, dt.time(10), dt.time(10, 30))
    blocked(bookings, ROOM, MONDAY, MONDAY)
    assert status_of(bookings, MEMBER, room.id) is BookingStatus.CANCELLED
    assert cancelled_by_of(bookings, MEMBER, room.id) is Canceller.ADMIN


def test_lifting_a_block_frees_the_space_but_does_not_restore_bookings(
    bookings: Bookings,
) -> None:
    desk = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    block = blocked(bookings, HALL_DESK, MONDAY, TUESDAY)
    lifted = bookings.lift_block(ADMIN, block.id, SUNDAY_NOON)
    assert isinstance(lifted, Block)
    assert lifted.lifted
    assert status_of(bookings, MEMBER, desk.id) is BookingStatus.CANCELLED
    assert state_of_space(bookings, HALL_DESK, MONDAY) is SpaceState.FREE
    desk_booked(bookings, OTHER_MEMBER, HALL_DESK, MONDAY)
    assert bookings.active_blocks(ADMIN, SUNDAY_NOON) == ()


def test_a_blocked_desk_refuses_bookings_and_checks_on_every_day_of_the_block(
    bookings: Bookings,
) -> None:
    blocked(bookings, HALL_DESK, MONDAY, WEDNESDAY)
    for day in (MONDAY, TUESDAY, WEDNESDAY):
        assert bookings.book_desk(MEMBER, HALL_DESK, day, SUNDAY_NOON) == Refusal(Reason.BLOCKED)
        assert bookings.check_desk_booking(MEMBER, HALL_DESK, day, SUNDAY_NOON) == Refusal(
            Reason.BLOCKED
        )
    assert isinstance(bookings.book_desk(MEMBER, HALL_DESK, THURSDAY, SUNDAY_NOON), DeskBooking)
    assert isinstance(bookings.book_desk(MEMBER, OTHER_DESK, MONDAY, SUNDAY_NOON), DeskBooking)


def test_a_blocked_room_refuses_bookings(bookings: Bookings) -> None:
    blocked(bookings, ROOM, MONDAY, MONDAY)
    slots = slots_between(dt.time(10), dt.time(10, 30))
    assert bookings.book_room(MEMBER, ROOM, MONDAY, slots, SUNDAY_NOON) == Refusal(Reason.BLOCKED)
    assert bookings.check_room_booking(MEMBER, ROOM, MONDAY, slots, SUNDAY_NOON) == Refusal(
        Reason.BLOCKED
    )
    assert isinstance(bookings.book_room(MEMBER, ROOM, TUESDAY, slots, SUNDAY_NOON), RoomBooking)


def test_the_blocked_state_shows_for_a_desk_and_for_every_slot_of_a_room(
    bookings: Bookings,
) -> None:
    blocked(bookings, HALL_DESK, MONDAY, MONDAY)
    blocked(bookings, ROOM, MONDAY, MONDAY)
    assert state_of_space(bookings, HALL_DESK, MONDAY) is SpaceState.BLOCKED
    assert state_of_space(bookings, OTHER_DESK, MONDAY) is SpaceState.FREE
    assert state_of_space(bookings, HALL_DESK, TUESDAY) is SpaceState.FREE
    room = next(space for space in state_of(bookings, MONDAY).spaces if space.id == ROOM)
    assert isinstance(room, RoomState)
    assert room.state is SpaceState.BLOCKED
    assert {slot.state for slot in room.slots} == {SpaceState.BLOCKED}
    assert state_of(bookings, MONDAY, ADMIN).to_json() == state_of(bookings, MONDAY).to_json()


def test_both_end_dates_of_a_block_are_included(bookings: Bookings) -> None:
    blocked(bookings, HALL_DESK, TUESDAY, WEDNESDAY)
    states = [
        state_of_space(bookings, HALL_DESK, day) for day in (MONDAY, TUESDAY, WEDNESDAY, THURSDAY)
    ]
    assert states == [SpaceState.FREE, SpaceState.BLOCKED, SpaceState.BLOCKED, SpaceState.FREE]


def test_a_one_day_block_is_allowed_and_starting_today_is_allowed(bookings: Bookings) -> None:
    block = blocked(bookings, HALL_DESK, SUNDAY, SUNDAY)
    assert (block.from_date, block.to_date) == (SUNDAY, SUNDAY)


def test_an_office_block_covers_every_desk_and_the_room_but_not_the_smoke_test_desk(
    bookings: Bookings, layout: Layout
) -> None:
    desk_booked(bookings, SMOKE, SMOKE_DESK, MONDAY)
    member_booking = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    room_booking = room_booked(bookings, MEMBER, MONDAY, dt.time(10), dt.time(10, 30))
    block = blocked(bookings, OFFICE_SCOPE, MONDAY, TUESDAY)
    assert block.scope == OFFICE_SCOPE
    assert status_of(bookings, MEMBER, member_booking.id) is BookingStatus.CANCELLED
    assert status_of(bookings, MEMBER, room_booking.id) is BookingStatus.CANCELLED
    desks = [desk.id for area in layout.areas for desk in area.desks]
    for space in state_of(bookings, MONDAY).spaces:
        assert space.state is SpaceState.BLOCKED, space.id
    assert len(state_of(bookings, TUESDAY).spaces) == len(desks) + 1
    for desk in desks:
        assert bookings.book_desk(OTHER_MEMBER, desk, TUESDAY, SUNDAY_NOON) == Refusal(
            Reason.BLOCKED
        )
    slots = slots_between(dt.time(10), dt.time(10, 30))
    assert bookings.book_room(OTHER_MEMBER, ROOM, TUESDAY, slots, SUNDAY_NOON) == Refusal(
        Reason.BLOCKED
    )


def test_an_office_block_leaves_the_smoke_test_desk_bookable_and_its_booking_active(
    bookings: Bookings,
) -> None:
    smoke_booking = desk_booked(bookings, SMOKE, SMOKE_DESK, MONDAY)
    preview = previewed(bookings, OFFICE_SCOPE, MONDAY, MONDAY)
    assert preview.affected == ()
    blocked(bookings, OFFICE_SCOPE, MONDAY, THURSDAY)
    assert isinstance(bookings.cancel(SMOKE, smoke_booking.id, SUNDAY_NOON), DeskBooking)
    again = bookings.book_desk(SMOKE, SMOKE_DESK, TUESDAY, SUNDAY_NOON)
    assert isinstance(again, DeskBooking)
    assert bookings.check_desk_booking(SMOKE, SMOKE_DESK, TUESDAY, SUNDAY_NOON) == Refusal(
        Reason.ALREADY_BOOKED_THAT_DAY, again
    )


def test_the_smoke_test_desk_cannot_be_blocked_on_its_own(bookings: Bookings) -> None:
    assert bookings.create_block(ADMIN, SMOKE_DESK, MONDAY, MONDAY, SUNDAY_NOON) == Refusal(
        Reason.UNKNOWN_SPACE
    )


def test_a_block_cannot_start_in_the_past(bookings: Bookings) -> None:
    yesterday = fixed(at(MONDAY))
    assert bookings.create_block(ADMIN, HALL_DESK, SUNDAY, MONDAY, yesterday) == Refusal(
        Reason.BLOCK_STARTS_IN_THE_PAST
    )
    assert bookings.preview_block(ADMIN, HALL_DESK, SUNDAY, MONDAY, yesterday) == Refusal(
        Reason.BLOCK_STARTS_IN_THE_PAST
    )
    assert bookings.active_blocks(ADMIN, yesterday) == ()


def test_today_for_the_start_of_a_block_is_the_date_in_dhaka_not_in_utc(
    bookings: Bookings,
) -> None:
    monday_in_dhaka = fixed(dt.datetime(2026, 11, 29, 18, 30, tzinfo=dt.UTC))
    assert bookings.create_block(ADMIN, HALL_DESK, SUNDAY, SUNDAY, monday_in_dhaka) == Refusal(
        Reason.BLOCK_STARTS_IN_THE_PAST
    )
    result = bookings.create_block(ADMIN, HALL_DESK, MONDAY, MONDAY, monday_in_dhaka)
    assert isinstance(result, Block)


def test_a_block_cannot_end_before_it_starts(bookings: Bookings) -> None:
    assert bookings.create_block(ADMIN, HALL_DESK, TUESDAY, MONDAY, SUNDAY_NOON) == Refusal(
        Reason.INVALID_RANGE
    )
    assert bookings.preview_block(ADMIN, HALL_DESK, TUESDAY, MONDAY, SUNDAY_NOON) == Refusal(
        Reason.INVALID_RANGE
    )


def test_a_block_needs_a_known_space(bookings: Bookings) -> None:
    assert bookings.create_block(ADMIN, "a9-d9", MONDAY, MONDAY, SUNDAY_NOON) == Refusal(
        Reason.UNKNOWN_SPACE
    )
    assert bookings.preview_block(ADMIN, "", MONDAY, MONDAY, SUNDAY_NOON) == Refusal(
        Reason.UNKNOWN_SPACE
    )


@pytest.mark.parametrize("actor", [MEMBER, OTHER_MEMBER])
def test_members_cannot_preview_create_lift_or_list_blocks(
    bookings: Bookings, actor: Member
) -> None:
    block = blocked(bookings, HALL_DESK, MONDAY, MONDAY)
    not_admin = Refusal(Reason.NOT_ADMIN)
    assert bookings.preview_block(actor, HALL_DESK, MONDAY, MONDAY, SUNDAY_NOON) == not_admin
    assert bookings.create_block(actor, OTHER_DESK, MONDAY, MONDAY, SUNDAY_NOON) == not_admin
    assert bookings.lift_block(actor, block.id, SUNDAY_NOON) == not_admin
    assert bookings.active_blocks(actor, SUNDAY_NOON) == not_admin
    assert state_of_space(bookings, OTHER_DESK, MONDAY) is SpaceState.FREE


def test_the_smoke_principal_cannot_manage_blocks(bookings: Bookings) -> None:
    refused = Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
    block = blocked(bookings, HALL_DESK, MONDAY, MONDAY)
    assert bookings.preview_block(SMOKE, HALL_DESK, MONDAY, MONDAY, SUNDAY_NOON) == refused
    assert bookings.create_block(SMOKE, OFFICE_SCOPE, MONDAY, MONDAY, SUNDAY_NOON) == refused
    assert bookings.lift_block(SMOKE, block.id, SUNDAY_NOON) == refused
    assert bookings.active_blocks(SMOKE, SUNDAY_NOON) == refused


def test_a_block_cannot_be_lifted_twice_or_when_unknown(bookings: Bookings) -> None:
    block = blocked(bookings, HALL_DESK, MONDAY, MONDAY)
    assert isinstance(bookings.lift_block(ADMIN, block.id, SUNDAY_NOON), Block)
    assert bookings.lift_block(ADMIN, block.id, SUNDAY_NOON) == Refusal(Reason.ALREADY_LIFTED)
    assert bookings.lift_block(ADMIN, 999, SUNDAY_NOON) == Refusal(Reason.UNKNOWN_BLOCK)


def test_active_blocks_lists_current_and_future_blocks_oldest_start_first(
    bookings: Bookings,
) -> None:
    later = blocked(bookings, ROOM, WEDNESDAY, THURSDAY)
    earlier = blocked(bookings, OFFICE_SCOPE, MONDAY, TUESDAY)
    lifted = blocked(bookings, OTHER_DESK, MONDAY, MONDAY)
    bookings.lift_block(ADMIN, lifted.id, SUNDAY_NOON)
    assert bookings.active_blocks(ADMIN, SUNDAY_NOON) == (earlier, later)


def test_a_block_that_has_ended_is_no_longer_active(bookings: Bookings) -> None:
    blocked(bookings, HALL_DESK, MONDAY, MONDAY)
    kept = blocked(bookings, HALL_DESK, TUESDAY, WEDNESDAY)
    assert bookings.active_blocks(ADMIN, fixed(at(TUESDAY))) == (kept,)


def test_an_ended_room_booking_today_stays_in_history_when_a_block_covers_today(
    bookings: Bookings,
) -> None:
    ended = room_booked(bookings, MEMBER, MONDAY, dt.time(9), dt.time(9, 30))
    upcoming = room_booked(bookings, OTHER_MEMBER, MONDAY, dt.time(15), dt.time(15, 30))
    clock = fixed(at(MONDAY, 13))
    preview = previewed(bookings, ROOM, MONDAY, MONDAY, clock)
    assert [booking.booking_id for booking in preview.affected] == [upcoming.id]
    blocked(bookings, ROOM, MONDAY, MONDAY, clock)
    assert status_of(bookings, MEMBER, ended.id) is BookingStatus.ACTIVE
    assert status_of(bookings, OTHER_MEMBER, upcoming.id) is BookingStatus.CANCELLED


def test_an_admin_can_still_cancel_nothing_that_a_block_already_cancelled(
    bookings: Bookings,
) -> None:
    desk = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    blocked(bookings, HALL_DESK, MONDAY, MONDAY)
    assert bookings.cancel(MEMBER, desk.id, SUNDAY_NOON) == Refusal(Reason.ALREADY_CANCELLED)


def test_a_block_remembers_the_admin_who_made_it(bookings: Bookings) -> None:
    other_admin = Admin(id="oid-9", email="chief@example.com", name="The Chief")
    block = blocked(bookings, HALL_DESK, MONDAY, MONDAY, actor=other_admin)
    assert block.created_by == other_admin.id


def test_a_clock_without_a_time_zone_is_refused_by_blocks(bookings: Bookings) -> None:
    naive = fixed(dt.datetime.fromisoformat("2026-11-29T12:00:00"))
    with pytest.raises(ValueError, match="time zone"):
        bookings.create_block(ADMIN, HALL_DESK, MONDAY, MONDAY, naive)


def test_blocks_survive_reopening_the_database(tmp_path: Path, layout: Layout) -> None:
    database = tmp_path / "devicedesk.sqlite3"
    first = Bookings(database, layout)
    block = blocked(first, HALL_DESK, MONDAY, MONDAY)
    reopened = Bookings(database, layout)
    assert reopened.active_blocks(ADMIN, SUNDAY_NOON) == (block,)
    assert reopened.book_desk(MEMBER, HALL_DESK, MONDAY, SUNDAY_NOON) == Refusal(Reason.BLOCKED)


DATES = (SUNDAY, MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY)
SPACES = (HALL_DESK, OTHER_DESK, SQUARE_DESK, ROOM)
SCOPES = (*SPACES, OFFICE_SCOPE)
FIRST_SLOT = slots_between(dt.time(10), dt.time(10, 30))
SECOND_SLOT = slots_between(dt.time(14), dt.time(14, 30))


class BlockMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.directory = Path(tempfile.mkdtemp())
        self.bookings = Bookings(self.directory / "devicedesk.sqlite3", load_layout())
        self.blocks: dict[int, tuple[str, dt.date, dt.date]] = {}

    def teardown(self) -> None:
        shutil.rmtree(self.directory, ignore_errors=True)

    def covers(self, space_id: str, date: dt.date) -> bool:
        return any(
            scope in {space_id, OFFICE_SCOPE} and first <= date <= last
            for scope, first, last in self.blocks.values()
        )

    @rule(
        actor=st.sampled_from(EVERY_ACTOR),
        desk=st.sampled_from([*SPACES[:3], SMOKE_DESK]),
        date=st.sampled_from(DATES),
    )
    def book_desk(self, actor: Actor, desk: str, date: dt.date) -> None:
        result = self.bookings.book_desk(actor, desk, date, SUNDAY_NOON)
        if isinstance(result, DeskBooking):
            assert desk == SMOKE_DESK or not self.covers(desk, date)

    @rule(
        actor=st.sampled_from(PEOPLE),
        date=st.sampled_from(DATES),
        slots=st.sampled_from([FIRST_SLOT, SECOND_SLOT]),
    )
    def book_room(self, actor: Actor, date: dt.date, slots: SlotRange) -> None:
        result = self.bookings.book_room(actor, ROOM, date, slots, SUNDAY_NOON)
        if isinstance(result, RoomBooking):
            assert not self.covers(ROOM, date)

    @rule(
        scope=st.sampled_from(SCOPES),
        first=st.sampled_from(DATES),
        length=st.integers(min_value=0, max_value=3),
    )
    def block(self, scope: str, first: dt.date, length: int) -> None:
        last = first + dt.timedelta(days=length)
        result = self.bookings.create_block(ADMIN, scope, first, last, SUNDAY_NOON)
        assert isinstance(result, Block), result
        self.blocks[result.id] = (scope, first, last)

    @rule(choice=st.integers(min_value=0, max_value=20))
    def lift(self, choice: int) -> None:
        if not self.blocks:
            return
        identifier = sorted(self.blocks)[choice % len(self.blocks)]
        result = self.bookings.lift_block(ADMIN, identifier, SUNDAY_NOON)
        assert isinstance(result, Block), result
        del self.blocks[identifier]

    @invariant()
    def blocked_spaces_are_shown_blocked_and_nothing_else_is(self) -> None:
        for date in DATES:
            state = state_of(self.bookings, date)
            for space in state.spaces:
                assert (space.state is SpaceState.BLOCKED) == self.covers(space.id, date), (
                    space.id,
                    date,
                )
                assert isinstance(space, DeskState | RoomState)

    @invariant()
    def no_active_booking_exists_inside_a_block(self) -> None:
        for date in DATES:
            day = self.bookings.holds_on(ADMIN, date, SUNDAY_NOON)
            assert not isinstance(day, Refusal)
            for space in day.spaces:
                if self.covers(space.id, date):
                    assert space.holds == (), (space.id, date)

    @invariant()
    def active_blocks_match_what_was_created_and_not_lifted(self) -> None:
        listed = self.bookings.active_blocks(ADMIN, SUNDAY_NOON)
        assert not isinstance(listed, Refusal)
        assert {block.id: (block.scope, block.from_date, block.to_date) for block in listed} == (
            self.blocks
        )

    @invariant()
    def the_smoke_test_desk_is_never_blocked(self) -> None:
        for date in (MONDAY, TUESDAY):
            result = self.bookings.check_desk_booking(SMOKE, SMOKE_DESK, date, SUNDAY_NOON)
            assert result != Refusal(Reason.BLOCKED)


BlockMachine.TestCase.settings = settings(max_examples=40, stateful_step_count=30, deadline=None)
TestBlockInvariants = BlockMachine.TestCase
