import datetime as dt
from pathlib import Path

import pytest

from devicedesk.booking import (
    Booking,
    Bookings,
    BookingStatus,
    Canceller,
    Clock,
    DeskBooking,
    DeskState,
    Reason,
    Refusal,
    SpaceState,
    State,
)
from devicedesk.identity import Actor, Admin, Member, SmokePrincipal
from devicedesk.layout import Layout, load_layout

DHAKA = dt.timezone(dt.timedelta(hours=6))
MEMBER = Member(id="oid-1", email="rk@example.com", name="Rahim Khan")
OTHER_MEMBER = Member(id="oid-2", email="sj@example.com", name="Sara Jahan")
ADMIN = Admin(id="oid-3", email="boss@example.com", name="The Boss")
SMOKE = SmokePrincipal()
MONDAY = dt.date(2026, 11, 30)
TUESDAY = dt.date(2026, 12, 1)
WEDNESDAY = dt.date(2026, 12, 2)
HALL_DESK = "a1-d3"
OTHER_DESK = "a1-d4"
SMOKE_DESK = "smoke-d1"


def at(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> dt.datetime:
    return dt.datetime(year, month, day, hour, minute, tzinfo=DHAKA)


def fixed(instant: dt.datetime) -> Clock:
    return lambda: instant


SUNDAY_NOON = fixed(at(2026, 11, 29))


@pytest.fixture
def layout() -> Layout:
    return load_layout()


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "devicedesk.sqlite3"


@pytest.fixture
def bookings(database: Path, layout: Layout) -> Bookings:
    return Bookings(database, layout)


def booked(
    bookings: Bookings, actor: Actor, desk: str, date: dt.date, clock: Clock = SUNDAY_NOON
) -> DeskBooking:
    result = bookings.book_desk(actor, desk, date, clock)
    assert isinstance(result, DeskBooking), result
    return result


def cancelled(
    bookings: Bookings, actor: Actor, booking_id: int, clock: Clock = SUNDAY_NOON
) -> DeskBooking:
    result = bookings.cancel(actor, booking_id, clock)
    assert isinstance(result, DeskBooking), result
    return result


def refused_cancel(
    bookings: Bookings, actor: Actor, booking_id: int, clock: Clock = SUNDAY_NOON
) -> Refusal:
    result = bookings.cancel(actor, booking_id, clock)
    assert isinstance(result, Refusal), result
    return result


def desk_state(
    bookings: Bookings,
    viewer: Member | Admin,
    desk: str,
    date: dt.date,
    clock: Clock = SUNDAY_NOON,
) -> DeskState:
    state = bookings.state_for_date(viewer, date, clock)
    assert isinstance(state, State)
    return next(
        space for space in state.spaces if isinstance(space, DeskState) and space.id == desk
    )


def listed(bookings: Bookings, actor: Actor, clock: Clock = SUNDAY_NOON) -> tuple[Booking, ...]:
    result = bookings.list_bookings(actor, clock)
    assert not isinstance(result, Refusal), result
    return result


def test_the_owner_cancels_and_the_booking_records_who_cancelled(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    result = cancelled(bookings, MEMBER, booking.id)
    assert result.id == booking.id
    assert result.status is BookingStatus.CANCELLED
    assert result.cancelled_by is Canceller.OWNER


def test_a_cancelled_desk_is_free_for_everyone_on_the_next_read(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    assert desk_state(bookings, OTHER_MEMBER, HALL_DESK, MONDAY).state is SpaceState.TAKEN
    cancelled(bookings, MEMBER, booking.id)
    for viewer in (MEMBER, OTHER_MEMBER, ADMIN):
        free = desk_state(bookings, viewer, HALL_DESK, MONDAY)
        assert free.state is SpaceState.FREE
        assert free.owner is None


def test_someone_else_can_book_the_desk_straight_after_it_is_cancelled(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    cancelled(bookings, MEMBER, booking.id)
    assert booked(bookings, OTHER_MEMBER, HALL_DESK, MONDAY).desk_id == HALL_DESK


def test_the_owner_can_book_another_desk_the_same_day_after_cancelling(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    cancelled(bookings, MEMBER, booking.id)
    assert booked(bookings, MEMBER, OTHER_DESK, MONDAY).desk_id == OTHER_DESK


def test_a_cancelled_booking_stays_in_the_owners_history(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    cancelled(bookings, MEMBER, booking.id)
    (entry,) = listed(bookings, MEMBER)
    assert entry.id == booking.id
    assert entry.status is BookingStatus.CANCELLED
    assert entry.cancelled_by is Canceller.OWNER


def test_cancelling_changes_nothing_for_other_bookings(bookings: Bookings) -> None:
    mine = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    theirs = booked(bookings, OTHER_MEMBER, OTHER_DESK, MONDAY)
    later = booked(bookings, MEMBER, HALL_DESK, TUESDAY)
    cancelled(bookings, MEMBER, mine.id)
    assert desk_state(bookings, MEMBER, OTHER_DESK, MONDAY).state is SpaceState.TAKEN
    assert desk_state(bookings, MEMBER, HALL_DESK, TUESDAY).state is SpaceState.MINE
    assert [entry.id for entry in listed(bookings, OTHER_MEMBER)] == [theirs.id]
    assert later.id in [entry.id for entry in listed(bookings, MEMBER)]


def test_someone_else_cannot_cancel_a_booking(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    assert refused_cancel(bookings, OTHER_MEMBER, booking.id).reason is Reason.NOT_OWNER
    assert desk_state(bookings, MEMBER, HALL_DESK, MONDAY).state is SpaceState.MINE


def test_an_admin_is_not_the_owner_until_admin_cancellation_arrives(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    assert refused_cancel(bookings, ADMIN, booking.id).reason is Reason.NOT_OWNER


def test_cancelling_an_unknown_booking_is_refused(bookings: Bookings) -> None:
    assert refused_cancel(bookings, MEMBER, 999).reason is Reason.UNKNOWN_BOOKING


def test_cancelling_twice_is_refused_and_keeps_the_first_cancellation(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    cancelled(bookings, MEMBER, booking.id)
    assert refused_cancel(bookings, MEMBER, booking.id).reason is Reason.ALREADY_CANCELLED
    assert [entry.status for entry in listed(bookings, MEMBER)] == [BookingStatus.CANCELLED]


def test_a_cancelled_booking_cannot_be_cancelled_by_someone_else_either(
    bookings: Bookings,
) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    cancelled(bookings, MEMBER, booking.id)
    assert refused_cancel(bookings, OTHER_MEMBER, booking.id).reason is Reason.NOT_OWNER


def test_today_can_be_cancelled_until_the_end_of_the_dhaka_day(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY, fixed(at(2026, 11, 30, 9)))
    late = fixed(at(2026, 11, 30, 23, 59))
    assert bookings.check_cancellation(MEMBER, booking.id, late) == booking
    assert cancelled(bookings, MEMBER, booking.id, late).status is BookingStatus.CANCELLED


def test_a_booking_cannot_be_cancelled_once_its_day_has_ended(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY, fixed(at(2026, 11, 30, 9)))
    after = fixed(at(2026, 12, 1, 0, 0))
    assert refused_cancel(bookings, MEMBER, booking.id, after).reason is Reason.BOOKING_ENDED
    assert desk_state(bookings, MEMBER, HALL_DESK, MONDAY, after).state is SpaceState.MINE


def test_the_day_ends_at_midnight_in_dhaka_not_in_utc(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY, fixed(at(2026, 11, 30, 9)))
    after_dhaka_midnight = fixed(dt.datetime(2026, 11, 30, 18, 1, tzinfo=dt.UTC))
    assert refused_cancel(bookings, MEMBER, booking.id, after_dhaka_midnight).reason is (
        Reason.BOOKING_ENDED
    )
    before_dhaka_midnight = fixed(dt.datetime(2026, 11, 30, 17, 59, tzinfo=dt.UTC))
    assert cancelled(bookings, MEMBER, booking.id, before_dhaka_midnight).id == booking.id


def test_checking_a_cancellation_changes_nothing(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    assert bookings.check_cancellation(MEMBER, booking.id, SUNDAY_NOON) == booking
    assert desk_state(bookings, MEMBER, HALL_DESK, MONDAY).state is SpaceState.MINE
    assert listed(bookings, MEMBER)[0].status is BookingStatus.ACTIVE


def test_checking_a_cancellation_gives_the_same_refusals(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    assert bookings.check_cancellation(OTHER_MEMBER, booking.id, SUNDAY_NOON) == Refusal(
        Reason.NOT_OWNER
    )
    assert bookings.check_cancellation(MEMBER, 999, SUNDAY_NOON) == Refusal(Reason.UNKNOWN_BOOKING)
    cancelled(bookings, MEMBER, booking.id)
    assert bookings.check_cancellation(MEMBER, booking.id, SUNDAY_NOON) == Refusal(
        Reason.ALREADY_CANCELLED
    )


def test_a_clock_without_a_time_zone_is_refused(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    naive = fixed(dt.datetime.fromisoformat("2026-11-29T12:00:00"))
    with pytest.raises(ValueError, match="time zone"):
        bookings.cancel(MEMBER, booking.id, naive)


def test_the_smoke_principal_cancels_its_own_smoke_test_desk_booking(bookings: Bookings) -> None:
    booking = booked(bookings, SMOKE, SMOKE_DESK, MONDAY)
    result = cancelled(bookings, SMOKE, booking.id)
    assert result.cancelled_by is Canceller.OWNER
    assert booked(bookings, SMOKE, SMOKE_DESK, MONDAY).desk_id == SMOKE_DESK


def test_the_smoke_principal_cannot_cancel_a_members_booking(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    result = refused_cancel(bookings, SMOKE, booking.id)
    assert result.reason is Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE
    assert desk_state(bookings, MEMBER, HALL_DESK, MONDAY).state is SpaceState.MINE


def test_nobody_can_cancel_the_smoke_principals_booking_but_the_smoke_principal(
    bookings: Bookings,
) -> None:
    booking = booked(bookings, SMOKE, SMOKE_DESK, MONDAY)
    for person in (MEMBER, ADMIN):
        assert refused_cancel(bookings, person, booking.id).reason is Reason.NOT_OWNER


def test_the_smoke_principal_cannot_list_bookings(bookings: Bookings) -> None:
    booked(bookings, MEMBER, HALL_DESK, MONDAY)
    assert bookings.list_bookings(SMOKE, SUNDAY_NOON) == Refusal(
        Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE
    )


def test_a_member_lists_only_their_own_bookings(bookings: Bookings) -> None:
    mine = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    booked(bookings, OTHER_MEMBER, OTHER_DESK, MONDAY)
    booked(bookings, SMOKE, SMOKE_DESK, MONDAY)
    assert [entry.id for entry in listed(bookings, MEMBER)] == [mine.id]


def test_a_member_with_no_bookings_lists_nothing(bookings: Bookings) -> None:
    assert listed(bookings, MEMBER) == ()


def test_upcoming_bookings_come_first_soonest_first_then_history_newest_first(
    bookings: Bookings,
) -> None:
    early = fixed(at(2026, 11, 22))
    past_one = booked(bookings, MEMBER, HALL_DESK, dt.date(2026, 11, 23), early)
    past_two = booked(bookings, MEMBER, HALL_DESK, dt.date(2026, 11, 24), early)
    wednesday = booked(bookings, MEMBER, HALL_DESK, WEDNESDAY)
    monday = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    tuesday = booked(bookings, MEMBER, HALL_DESK, TUESDAY)
    cancelled_one = booked(bookings, MEMBER, OTHER_DESK, dt.date(2026, 12, 3))
    cancelled(bookings, MEMBER, cancelled_one.id)
    order = [entry.id for entry in listed(bookings, MEMBER)]
    assert order == [
        monday.id,
        tuesday.id,
        wednesday.id,
        cancelled_one.id,
        past_two.id,
        past_one.id,
    ]


def test_a_booking_that_has_ended_is_past_not_upcoming(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY, fixed(at(2026, 11, 30, 9)))
    tuesday = fixed(at(2026, 12, 1, 9))
    (entry,) = listed(bookings, MEMBER, tuesday)
    assert entry == booking
    assert entry.has_ended(tuesday) is True
    assert entry.is_upcoming(tuesday) is False
    assert entry.has_ended(fixed(at(2026, 11, 30, 23, 59))) is False


def test_a_cancelled_booking_is_never_upcoming(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    done = cancelled(bookings, MEMBER, booking.id)
    assert done.is_upcoming(SUNDAY_NOON) is False
    assert booking.is_upcoming(SUNDAY_NOON) is True
