import datetime as dt
import shutil
import tempfile
from pathlib import Path

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from devicedesk.booking import (
    SMOKE_PRINCIPAL_ID,
    Booking,
    Bookings,
    BookingStatus,
    Canceller,
    Clock,
    DayHolds,
    DeskBooking,
    Reason,
    Refusal,
    RoomBooking,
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
OTHER_ADMIN = Admin(id="oid-4", email="chief@example.com", name="The Chief")
SMOKE = SmokePrincipal()
PEOPLE: tuple[Member | Admin, ...] = (MEMBER, OTHER_MEMBER, ADMIN, OTHER_ADMIN)
EVERY_ACTOR: tuple[Actor, ...] = (*PEOPLE, SMOKE)
MONDAY = dt.date(2026, 11, 30)
TUESDAY = dt.date(2026, 12, 1)
HALL_DESK = "a1-d3"
OTHER_DESK = "a1-d4"
SMOKE_DESK = "smoke-d1"
ROOM = "mr1"
EN_DASH = chr(0x2013)


def at(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> dt.datetime:
    return dt.datetime(year, month, day, hour, minute, tzinfo=DHAKA)


def fixed(instant: dt.datetime) -> Clock:
    return lambda: instant


SUNDAY_NOON = fixed(at(2026, 11, 29))
TUESDAY_MORNING = fixed(at(2026, 12, 1, 9))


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


def room_booked(
    bookings: Bookings, actor: Actor, date: dt.date, first: dt.time, last: dt.time
) -> RoomBooking:
    start = slot_starting_at(first)
    end = slot_starting_at(last)
    assert start is not None
    assert end is not None
    result = bookings.book_room(actor, ROOM, date, SlotRange(start, end), SUNDAY_NOON)
    assert isinstance(result, RoomBooking), result
    return result


def day_holds(
    bookings: Bookings, actor: Actor, date: dt.date, clock: Clock = SUNDAY_NOON
) -> DayHolds:
    result = bookings.holds_on(actor, date, clock)
    assert isinstance(result, DayHolds), result
    return result


def listed(bookings: Bookings, actor: Actor) -> tuple[Booking, ...]:
    result = bookings.list_bookings(actor, SUNDAY_NOON)
    assert not isinstance(result, Refusal), result
    return result


def holds_of(day: DayHolds, space_id: str) -> tuple[tuple[int, str, str], ...]:
    space = next(space for space in day.spaces if space.id == space_id)
    return tuple((hold.booking_id, hold.owner_name, hold.times) for hold in space.holds)


def test_an_admin_cancels_a_members_desk_booking_and_it_is_marked_cancelled_by_admin(
    bookings: Bookings,
) -> None:
    booking = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    result = bookings.cancel(ADMIN, booking.id, SUNDAY_NOON)
    assert isinstance(result, DeskBooking)
    assert result.status is BookingStatus.CANCELLED
    assert result.cancelled_by is Canceller.ADMIN
    (seen,) = listed(bookings, MEMBER)
    assert seen.status is BookingStatus.CANCELLED
    assert seen.cancelled_by is Canceller.ADMIN


def test_an_admin_cancels_a_room_booking_that_has_started(bookings: Bookings) -> None:
    booking = room_booked(bookings, MEMBER, MONDAY, dt.time(10), dt.time(10, 30))
    result = bookings.cancel(ADMIN, booking.id, fixed(at(2026, 11, 30, 10, 15)))
    assert isinstance(result, RoomBooking)
    assert result.cancelled_by is Canceller.ADMIN


def test_the_freed_desk_is_free_for_everyone_straight_away(bookings: Bookings) -> None:
    booking = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    bookings.cancel(ADMIN, booking.id, SUNDAY_NOON)
    state = bookings.state_for_date(OTHER_MEMBER, MONDAY, SUNDAY_NOON)
    assert isinstance(state, State)
    assert next(space for space in state.spaces if space.id == HALL_DESK).state is SpaceState.FREE
    desk_booked(bookings, OTHER_MEMBER, HALL_DESK, MONDAY)


def test_an_admin_cancelling_their_own_booking_is_cancelled_by_the_owner(
    bookings: Bookings,
) -> None:
    booking = desk_booked(bookings, ADMIN, HALL_DESK, MONDAY)
    result = bookings.cancel(ADMIN, booking.id, SUNDAY_NOON)
    assert isinstance(result, DeskBooking)
    assert result.cancelled_by is Canceller.OWNER


def test_a_member_still_cannot_cancel_someone_elses_booking(bookings: Bookings) -> None:
    booking = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    assert bookings.cancel(OTHER_MEMBER, booking.id, SUNDAY_NOON) == Refusal(Reason.NOT_OWNER)


def test_an_admin_cannot_cancel_a_booking_that_has_ended_or_is_already_cancelled(
    bookings: Bookings,
) -> None:
    booking = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    assert bookings.cancel(ADMIN, booking.id, TUESDAY_MORNING) == Refusal(Reason.BOOKING_ENDED)
    other = desk_booked(bookings, MEMBER, OTHER_DESK, TUESDAY)
    bookings.cancel(MEMBER, other.id, SUNDAY_NOON)
    assert bookings.cancel(ADMIN, other.id, SUNDAY_NOON) == Refusal(Reason.ALREADY_CANCELLED)


def test_an_admin_cannot_cancel_a_booking_that_does_not_exist(bookings: Bookings) -> None:
    assert bookings.cancel(ADMIN, 999, SUNDAY_NOON) == Refusal(Reason.UNKNOWN_BOOKING)


def test_checking_an_admin_cancellation_changes_nothing(bookings: Bookings) -> None:
    booking = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    assert bookings.check_cancellation(ADMIN, booking.id, SUNDAY_NOON) == booking
    (seen,) = listed(bookings, MEMBER)
    assert seen.status is BookingStatus.ACTIVE


def test_the_admin_view_lists_every_space_with_its_owner_and_times(bookings: Bookings) -> None:
    desk = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    room = room_booked(bookings, OTHER_MEMBER, MONDAY, dt.time(10), dt.time(10, 30))
    day = day_holds(bookings, ADMIN, MONDAY)
    assert day.date == MONDAY
    assert holds_of(day, HALL_DESK) == ((desk.id, "Rahim Khan", "all day"),)
    assert holds_of(day, ROOM) == ((room.id, "Sara Jahan", f"10:00{EN_DASH}11:00"),)
    assert holds_of(day, OTHER_DESK) == ()
    ids = [space.id for space in day.spaces]
    assert HALL_DESK in ids
    assert ROOM in ids
    assert len(ids) == len(set(ids))


def test_the_admin_view_hides_the_smoke_test_desk(bookings: Bookings) -> None:
    desk_booked(bookings, SMOKE, SMOKE_DESK, MONDAY)
    assert SMOKE_DESK not in [space.id for space in day_holds(bookings, ADMIN, MONDAY).spaces]


def test_the_admin_view_leaves_out_cancelled_bookings(bookings: Bookings) -> None:
    booking = desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    bookings.cancel(MEMBER, booking.id, SUNDAY_NOON)
    assert holds_of(day_holds(bookings, ADMIN, MONDAY), HALL_DESK) == ()


def test_the_admin_view_lists_room_bookings_in_time_order(bookings: Bookings) -> None:
    later = room_booked(bookings, MEMBER, MONDAY, dt.time(14), dt.time(14, 30))
    earlier = room_booked(bookings, OTHER_MEMBER, MONDAY, dt.time(9), dt.time(9, 30))
    day = day_holds(bookings, ADMIN, MONDAY)
    assert [booking_id for booking_id, _, _ in holds_of(day, ROOM)] == [earlier.id, later.id]


def test_the_admin_view_works_for_dates_outside_the_booking_window(bookings: Bookings) -> None:
    assert day_holds(bookings, ADMIN, dt.date(2026, 1, 4)).spaces


def test_the_admin_view_marks_which_holds_can_still_be_cancelled(bookings: Bookings) -> None:
    desk_booked(bookings, MEMBER, HALL_DESK, MONDAY)
    live = day_holds(bookings, ADMIN, MONDAY)
    (hold,) = next(space for space in live.spaces if space.id == HALL_DESK).holds
    assert hold.cancellable
    ended = day_holds(bookings, ADMIN, MONDAY, TUESDAY_MORNING)
    (past,) = next(space for space in ended.spaces if space.id == HALL_DESK).holds
    assert not past.cancellable


def test_the_admin_view_refuses_members(bookings: Bookings) -> None:
    desk_booked(bookings, OTHER_MEMBER, HALL_DESK, MONDAY)
    assert bookings.holds_on(MEMBER, MONDAY, SUNDAY_NOON) == Refusal(Reason.NOT_ADMIN)


def test_the_admin_view_refuses_the_smoke_principal(bookings: Bookings) -> None:
    assert bookings.holds_on(SMOKE, MONDAY, SUNDAY_NOON) == Refusal(
        Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE
    )


def test_a_clock_without_a_time_zone_is_refused_by_the_admin_view(bookings: Bookings) -> None:
    naive = fixed(dt.datetime.fromisoformat("2026-11-29T12:00:00"))
    with pytest.raises(ValueError, match="time zone"):
        bookings.holds_on(ADMIN, MONDAY, naive)


def test_booking_always_makes_the_caller_the_owner(bookings: Bookings) -> None:
    assert desk_booked(bookings, ADMIN, HALL_DESK, MONDAY).owner_id == ADMIN.id
    room = room_booked(bookings, ADMIN, MONDAY, dt.time(10), dt.time(10, 30))
    assert room.owner_id == ADMIN.id
    assert bookings.list_bookings(MEMBER, SUNDAY_NOON) == ()


def may_cancel(actor: Actor, owner: str) -> bool:
    if isinstance(actor, SmokePrincipal):
        return owner == SMOKE_PRINCIPAL_ID
    if owner == SMOKE_PRINCIPAL_ID:
        return False
    return isinstance(actor, Admin) or actor.id == owner


def refusal_for(actor: Actor, owner: str | None, already_cancelled: bool) -> Reason | None:
    if owner is None:
        return Reason.UNKNOWN_BOOKING
    if not may_cancel(actor, owner):
        if isinstance(actor, SmokePrincipal):
            return Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE
        return Reason.NOT_OWNER
    return Reason.ALREADY_CANCELLED if already_cancelled else None


class CancelMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.directory = Path(tempfile.mkdtemp())
        self.bookings = Bookings(self.directory / "devicedesk.sqlite3", load_layout())
        self.owners: dict[int, str] = {}
        self.cancelled: dict[int, Canceller | None] = {}

    def teardown(self) -> None:
        shutil.rmtree(self.directory, ignore_errors=True)

    @rule(
        actor=st.sampled_from(EVERY_ACTOR),
        desk=st.sampled_from([HALL_DESK, OTHER_DESK, "a1-d5", SMOKE_DESK]),
        date=st.sampled_from([MONDAY, TUESDAY, dt.date(2026, 12, 2), dt.date(2026, 12, 3)]),
    )
    def book(self, actor: Actor, desk: str, date: dt.date) -> None:
        result = self.bookings.book_desk(actor, desk, date, SUNDAY_NOON)
        if isinstance(result, DeskBooking):
            self.owners[result.id] = result.owner_id

    @rule(actor=st.sampled_from(EVERY_ACTOR), booking_id=st.integers(min_value=1, max_value=12))
    def cancel(self, actor: Actor, booking_id: int) -> None:
        owner = self.owners.get(booking_id)
        expected = refusal_for(actor, owner, booking_id in self.cancelled)
        result = self.bookings.cancel(actor, booking_id, SUNDAY_NOON)
        if expected is not None:
            assert result == Refusal(expected), (result, expected)
            return
        assert isinstance(result, DeskBooking), result
        assert owner is not None
        mine = isinstance(actor, SmokePrincipal) or actor.id == owner
        assert result.cancelled_by is (Canceller.OWNER if mine else Canceller.ADMIN)
        self.cancelled[booking_id] = result.cancelled_by

    @invariant()
    def every_cancellation_was_by_the_owner_or_an_admin(self) -> None:
        for person in PEOPLE:
            for booking in listed(self.bookings, person):
                assert self.owners[booking.id] == person.id
                assert booking.cancelled_by == self.cancelled.get(booking.id)
                assert (booking.status is BookingStatus.CANCELLED) == (booking.id in self.cancelled)
        for booking_id, canceller in self.cancelled.items():
            owner = self.owners[booking_id]
            assert canceller is Canceller.OWNER or owner != SMOKE_PRINCIPAL_ID


CancelMachine.TestCase.settings = settings(max_examples=40, stateful_step_count=30, deadline=None)
TestCancelInvariants = CancelMachine.TestCase
