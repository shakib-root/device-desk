import datetime as dt
import itertools
import shutil
import tempfile
import threading
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule

from devicedesk.booking import (
    DHAKA,
    SLOT_COUNT,
    SMOKE_PRINCIPAL_ID,
    Bookings,
    BookingStatus,
    Canceller,
    Clock,
    DeskBooking,
    Reason,
    Refusal,
    RoomBooking,
    RoomState,
    SlotRange,
    SlotState,
    SpaceState,
    State,
    slot_ending_at,
    slot_starting_at,
)
from devicedesk.identity import Actor, Admin, Member, SmokePrincipal
from devicedesk.layout import Layout, MeetingRoom, MeetingRooms, load_layout

MEMBER = Member(id="oid-1", email="rk@example.com", name="Rahim Khan")
OTHER_MEMBER = Member(id="oid-2", email="sj@example.com", name="Sara Jahan")
ADMIN = Admin(id="oid-3", email="boss@example.com", name="The Boss")
SMOKE = SmokePrincipal()
PEOPLE: tuple[Member | Admin, ...] = (MEMBER, OTHER_MEMBER, ADMIN)
EVERY_ACTOR: tuple[Actor, ...] = (*PEOPLE, SMOKE)
SUNDAY = dt.date(2026, 11, 29)
MONDAY = dt.date(2026, 11, 30)
TUESDAY = dt.date(2026, 12, 1)
FRIDAY = dt.date(2026, 12, 4)
DAY_FOURTEEN = dt.date(2026, 12, 13)
DAY_FIFTEEN = dt.date(2026, 12, 14)
ROOM = "mr1"
ROOM_IDS = (ROOM, "mr2", "a1-d3", "smoke-d1")


def at(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> dt.datetime:
    return dt.datetime(year, month, day, hour, minute, tzinfo=DHAKA)


def fixed(instant: dt.datetime) -> Clock:
    return lambda: instant


SUNDAY_NOON = fixed(at(2026, 11, 29))
SUNDAY_EARLY = fixed(at(2026, 11, 29, 7))


@pytest.fixture
def layout() -> Layout:
    return load_layout()


@pytest.fixture
def bookings(tmp_path: Path, layout: Layout) -> Bookings:
    return Bookings(tmp_path / "devicedesk.sqlite3", layout)


def slot(hour: int, minute: int = 0) -> int:
    found = slot_starting_at(dt.time(hour, minute))
    assert found is not None
    return found


def last_slot_ending(hour: int, minute: int = 0) -> int:
    found = slot_ending_at(dt.time(hour, minute))
    assert found is not None
    return found


def booked(
    bookings: Bookings,
    actor: Actor,
    date: dt.date,
    start: int,
    end: int,
    *,
    clock: Clock = SUNDAY_EARLY,
    room: str = ROOM,
) -> RoomBooking:
    result = bookings.book_room(actor, room, date, SlotRange(start, end), clock)
    assert isinstance(result, RoomBooking), result
    return result


def refused(
    bookings: Bookings,
    actor: Actor,
    date: dt.date,
    start: int,
    end: int,
    *,
    clock: Clock = SUNDAY_EARLY,
    room: str = ROOM,
) -> Refusal:
    result = bookings.book_room(actor, room, date, SlotRange(start, end), clock)
    assert isinstance(result, Refusal), result
    return result


def room_in(
    bookings: Bookings, viewer: Actor, date: dt.date, clock: Clock = SUNDAY_EARLY
) -> RoomState:
    state = bookings.state_for_date(viewer, date, clock)
    assert isinstance(state, State)
    rooms = [space for space in state.spaces if isinstance(space, RoomState)]
    assert len(rooms) == 1
    return rooms[0]


def held(room: RoomState) -> list[int]:
    return [number for number, each in enumerate(room.slots) if each.state is not SpaceState.FREE]


def test_the_slots_run_from_nine_to_six_in_half_hours() -> None:
    assert SLOT_COUNT == 18
    assert slot_starting_at(dt.time(9, 0)) == 0
    assert slot_starting_at(dt.time(17, 30)) == 17
    assert slot_ending_at(dt.time(9, 30)) == 0
    assert slot_ending_at(dt.time(18, 0)) == 17


@pytest.mark.parametrize("time", [dt.time(8, 30), dt.time(9, 15), dt.time(18, 0), dt.time(23, 0)])
def test_a_time_that_does_not_start_a_slot_has_no_start_slot(time: dt.time) -> None:
    assert slot_starting_at(time) is None


@pytest.mark.parametrize("time", [dt.time(9, 0), dt.time(9, 45), dt.time(18, 30)])
def test_a_time_that_does_not_end_a_slot_has_no_end_slot(time: dt.time) -> None:
    assert slot_ending_at(time) is None


def test_a_room_booking_is_owned_by_the_actor_and_stored_in_utc(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(11, 30))
    assert booking.owner_id == MEMBER.id
    assert booking.room_id == ROOM
    assert booking.date == MONDAY
    assert booking.status is BookingStatus.ACTIVE
    assert booking.starts_at == dt.datetime(2026, 11, 30, 4, 0, tzinfo=dt.UTC)
    assert booking.ends_at == dt.datetime(2026, 11, 30, 5, 30, tzinfo=dt.UTC)
    assert booking.starts_at.utcoffset() == dt.timedelta(0)
    assert booking.starts_at.astimezone(DHAKA) == at(2026, 11, 30, 10)
    assert booking.ends_at.astimezone(DHAKA) == at(2026, 11, 30, 11, 30)


def test_exactly_two_hours_is_allowed(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(12))
    assert booking.ends_at - booking.starts_at == dt.timedelta(hours=2)


def test_two_and_a_half_hours_is_refused_as_too_long(bookings: Bookings) -> None:
    result = refused(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(12, 30))
    assert result.reason is Reason.TOO_LONG
    assert held(room_in(bookings, MEMBER, MONDAY)) == []


def test_a_single_slot_is_allowed(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, MONDAY, slot(9), slot(9))
    assert booking.ends_at - booking.starts_at == dt.timedelta(minutes=30)


def test_the_first_and_last_slots_of_the_day_are_allowed(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, 0, 0)
    booked(bookings, MEMBER, MONDAY, 17, 17)


@pytest.mark.parametrize(("start", "end"), [(-1, 2), (0, 18), (5, 4), (18, 18), (-3, -1)])
def test_slots_outside_the_day_or_backwards_are_invalid(
    bookings: Bookings, start: int, end: int
) -> None:
    assert refused(bookings, MEMBER, MONDAY, start, end).reason is Reason.INVALID_SLOTS


def test_back_to_back_bookings_by_different_members_are_allowed(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(11))
    booked(bookings, OTHER_MEMBER, MONDAY, slot(11), last_slot_ending(12))
    assert held(room_in(bookings, ADMIN, MONDAY)) == [2, 3, 4, 5]


def test_back_to_back_bookings_by_one_member_are_allowed(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(12))
    booked(bookings, MEMBER, MONDAY, slot(12), last_slot_ending(14))


def test_overlapping_someone_elses_booking_is_refused_as_overlap(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(11, 30))
    for start, end in [(slot(9), slot(10)), (slot(11), slot(12)), (slot(10), slot(10))]:
        result = refused(bookings, OTHER_MEMBER, MONDAY, start, end)
        assert result.reason is Reason.OVERLAP
        assert result.existing is None
    assert held(room_in(bookings, ADMIN, MONDAY)) == [2, 3, 4]


def test_a_booking_inside_another_is_refused_as_overlap(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(12))
    assert refused(bookings, OTHER_MEMBER, MONDAY, slot(10, 30), slot(10, 30)).reason is (
        Reason.OVERLAP
    )


def test_a_booking_around_another_is_refused_as_overlap(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, slot(11), slot(11, 30))
    assert refused(bookings, OTHER_MEMBER, MONDAY, slot(10), last_slot_ending(12)).reason is (
        Reason.OVERLAP
    )


def test_the_same_member_cannot_overlap_themselves_and_gets_the_existing_booking(
    bookings: Bookings,
) -> None:
    first = booked(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(11, 30))
    result = refused(bookings, MEMBER, MONDAY, slot(11), slot(12))
    assert result.reason is Reason.OVERLAP
    assert result.existing == first


def test_the_same_member_cannot_overlap_themselves_in_another_room(
    tmp_path: Path, layout: Layout
) -> None:
    rooms = (*layout.meeting_rooms.rooms, MeetingRoom(id="mr2", label="Second Room", capacity=4))
    both = replace(layout, meeting_rooms=MeetingRooms(layout.meeting_rooms.name, rooms))
    two_rooms = Bookings(tmp_path / "two.sqlite3", both)
    first = booked(two_rooms, MEMBER, MONDAY, slot(10), last_slot_ending(11), room=ROOM)
    result = refused(two_rooms, MEMBER, MONDAY, slot(10, 30), slot(11), room="mr2")
    assert result.reason is Reason.OVERLAP
    assert result.existing == first
    booked(two_rooms, OTHER_MEMBER, MONDAY, slot(10), last_slot_ending(11), room="mr2")
    booked(two_rooms, MEMBER, MONDAY, slot(11), last_slot_ending(12), room="mr2")


def test_overlap_is_per_date(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(11))
    booked(bookings, OTHER_MEMBER, TUESDAY, slot(10), last_slot_ending(11))
    booked(bookings, MEMBER, TUESDAY, slot(12), last_slot_ending(13))


def test_a_member_can_hold_a_desk_and_a_room_on_the_same_day(bookings: Bookings) -> None:
    desk = bookings.book_desk(MEMBER, "a1-d3", MONDAY, SUNDAY_NOON)
    assert isinstance(desk, DeskBooking)
    booked(bookings, MEMBER, MONDAY, slot(10), slot(10))


def test_friday_is_not_a_work_day(bookings: Bookings) -> None:
    assert refused(bookings, MEMBER, FRIDAY, slot(10), slot(10)).reason is Reason.NOT_WORK_DAY


def test_day_fourteen_is_bookable_and_day_fifteen_is_outside_the_window(
    bookings: Bookings,
) -> None:
    booked(bookings, MEMBER, DAY_FOURTEEN, slot(10), slot(10))
    result = refused(bookings, MEMBER, DAY_FIFTEEN, slot(10), slot(10))
    assert result.reason is Reason.OUTSIDE_WINDOW


def test_yesterday_is_outside_the_window(bookings: Bookings) -> None:
    result = refused(bookings, MEMBER, dt.date(2026, 11, 28), slot(10), slot(10))
    assert result.reason is Reason.OUTSIDE_WINDOW


def test_a_slot_that_ended_today_is_refused(bookings: Bookings) -> None:
    clock = fixed(at(2026, 11, 29, 11, 30))
    result = refused(bookings, MEMBER, SUNDAY, slot(10), slot(10, 30), clock=clock)
    assert result.reason is Reason.SLOT_ENDED
    assert held(room_in(bookings, MEMBER, SUNDAY, clock)) == []


def test_a_booking_that_starts_in_an_ended_slot_is_refused_even_if_it_ends_later(
    bookings: Bookings,
) -> None:
    clock = fixed(at(2026, 11, 29, 11, 30))
    result = refused(bookings, MEMBER, SUNDAY, slot(10), last_slot_ending(12), clock=clock)
    assert result.reason is Reason.SLOT_ENDED


def test_the_slot_in_progress_can_be_booked(bookings: Bookings) -> None:
    clock = fixed(at(2026, 11, 29, 11, 10))
    booking = booked(bookings, MEMBER, SUNDAY, slot(11), last_slot_ending(12), clock=clock)
    assert booking.starts_at.astimezone(DHAKA) == at(2026, 11, 29, 11)


def test_the_next_slot_can_be_booked_the_moment_the_previous_one_ends(
    bookings: Bookings,
) -> None:
    clock = fixed(at(2026, 11, 29, 11, 30))
    booked(bookings, MEMBER, SUNDAY, slot(11, 30), slot(11, 30), clock=clock)


def test_every_slot_is_refused_once_the_day_is_over(bookings: Bookings) -> None:
    clock = fixed(at(2026, 11, 29, 18, 0))
    assert refused(bookings, MEMBER, SUNDAY, 17, 17, clock=clock).reason is Reason.SLOT_ENDED


def test_slots_before_nine_are_bookable_in_the_early_morning(bookings: Bookings) -> None:
    booked(bookings, MEMBER, SUNDAY, 0, 3, clock=fixed(at(2026, 11, 29, 0, 5)))


def test_the_dhaka_date_decides_today_not_the_utc_date(bookings: Bookings) -> None:
    clock = fixed(dt.datetime(2026, 11, 29, 18, 30, tzinfo=dt.UTC))
    assert refused(bookings, MEMBER, SUNDAY, slot(10), slot(10), clock=clock).reason is (
        Reason.OUTSIDE_WINDOW
    )
    booked(bookings, MEMBER, MONDAY, slot(10), slot(10), clock=clock)


def test_the_smoke_principal_cannot_book_a_room(bookings: Bookings) -> None:
    result = refused(bookings, SMOKE, MONDAY, slot(10), slot(10))
    assert result.reason is Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE


@pytest.mark.parametrize("space", ["a1-d3", "smoke-d1", "nowhere"])
def test_only_the_meeting_room_can_be_booked_as_a_room(bookings: Bookings, space: str) -> None:
    result = refused(bookings, MEMBER, MONDAY, slot(10), slot(10), room=space)
    assert result.reason is Reason.UNKNOWN_SPACE


def test_an_admin_books_a_room_for_themselves(bookings: Bookings) -> None:
    assert booked(bookings, ADMIN, MONDAY, slot(10), slot(10)).owner_id == ADMIN.id


def test_the_room_is_partly_booked_when_some_slots_are_held_by_others(
    bookings: Bookings,
) -> None:
    booked(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(11))
    room = room_in(bookings, OTHER_MEMBER, MONDAY)
    assert room.state is SpaceState.PARTLY_BOOKED
    assert [each.state for each in room.slots[2:4]] == [SpaceState.TAKEN, SpaceState.TAKEN]
    assert room.slots[1].state is SpaceState.FREE
    assert room.slots[4].state is SpaceState.FREE


def test_the_room_is_free_when_nothing_is_held(bookings: Bookings) -> None:
    room = room_in(bookings, MEMBER, MONDAY)
    assert room.state is SpaceState.FREE
    assert len(room.slots) == SLOT_COUNT
    assert all(each.owner is None for each in room.slots)


def test_the_room_is_mine_when_the_viewer_holds_any_slot(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, slot(10), slot(10))
    mine = room_in(bookings, MEMBER, MONDAY)
    assert mine.state is SpaceState.MINE
    assert mine.slots[2].state is SpaceState.MINE
    assert mine.slots[2].owner is None
    assert room_in(bookings, OTHER_MEMBER, MONDAY).state is SpaceState.PARTLY_BOOKED


def test_taken_slots_name_who_holds_them(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, slot(10), slot(10))
    held_slot = room_in(bookings, OTHER_MEMBER, MONDAY).slots[2]
    assert held_slot.state is SpaceState.TAKEN
    assert held_slot.owner is not None
    assert held_slot.owner.initials == "RK"
    assert held_slot.owner.name == "Rahim Khan"


def test_the_room_is_taken_when_every_slot_is_held_by_others(bookings: Bookings) -> None:
    for first in range(0, SLOT_COUNT, 4):
        booked(bookings, MEMBER, MONDAY, first, min(first + 3, SLOT_COUNT - 1))
    room = room_in(bookings, OTHER_MEMBER, MONDAY)
    assert room.state is SpaceState.TAKEN
    assert all(each.state is SpaceState.TAKEN for each in room.slots)


def test_a_full_room_is_mine_for_a_viewer_who_holds_any_slot(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, 0, 3)
    booked(bookings, MEMBER, MONDAY, 4, 7)
    booked(bookings, OTHER_MEMBER, MONDAY, 8, 11)
    booked(bookings, ADMIN, MONDAY, 12, 15)
    booked(bookings, OTHER_MEMBER, MONDAY, 16, 17)
    assert room_in(bookings, MEMBER, MONDAY).state is SpaceState.MINE
    assert room_in(bookings, ADMIN, MONDAY).state is SpaceState.MINE
    assert room_in(bookings, OTHER_MEMBER, MONDAY).state is SpaceState.MINE


def test_state_json_carries_slot_owners(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, slot(10), slot(10))
    shown = room_in(bookings, OTHER_MEMBER, MONDAY).to_json()
    slots = shown["slots"]
    assert isinstance(slots, list)
    assert slots[2] == {
        "start": "10:00",
        "end": "10:30",
        "state": "taken",
        "owner": {"initials": "RK", "name": "Rahim Khan"},
    }
    assert slots[3] == {"start": "10:30", "end": "11:00", "state": "free", "owner": None}
    assert shown["state"] == "partly_booked"


def test_the_booking_survives_reopening_the_database(tmp_path: Path, layout: Layout) -> None:
    database = tmp_path / "again.sqlite3"
    booked(Bookings(database, layout), MEMBER, MONDAY, slot(10), slot(10))
    assert room_in(Bookings(database, layout), MEMBER, MONDAY).state is SpaceState.MINE


def test_a_failed_booking_changes_nothing(bookings: Bookings) -> None:
    booked(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(11))
    before = room_in(bookings, ADMIN, MONDAY)
    refused(bookings, OTHER_MEMBER, MONDAY, slot(10, 30), last_slot_ending(12))
    assert room_in(bookings, ADMIN, MONDAY) == before


def test_cancelling_a_room_booking_frees_every_slot_at_once(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, MONDAY, slot(10), last_slot_ending(11))
    result = bookings.cancel(MEMBER, booking.id, SUNDAY_NOON)
    assert isinstance(result, RoomBooking)
    assert result.status is BookingStatus.CANCELLED
    assert result.cancelled_by is Canceller.OWNER
    for viewer in PEOPLE:
        room = room_in(bookings, viewer, MONDAY)
        assert room.state is SpaceState.FREE
        assert held(room) == []
    booked(bookings, OTHER_MEMBER, MONDAY, slot(10), last_slot_ending(11))


def test_a_booking_that_has_started_is_cancelled_entirely(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, SUNDAY, slot(11), last_slot_ending(12, 30))
    clock = fixed(at(2026, 11, 29, 11, 45))
    result = bookings.cancel(MEMBER, booking.id, clock)
    assert isinstance(result, RoomBooking)
    assert result.status is BookingStatus.CANCELLED
    assert held(room_in(bookings, OTHER_MEMBER, SUNDAY, clock)) == []


def test_a_booking_that_has_ended_cannot_be_cancelled(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, SUNDAY, slot(10), slot(10))
    clock = fixed(at(2026, 11, 29, 10, 30))
    assert bookings.cancel(MEMBER, booking.id, clock) == Refusal(Reason.BOOKING_ENDED)


def test_only_the_owner_can_cancel_a_room_booking(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, MONDAY, slot(10), slot(10))
    assert bookings.cancel(OTHER_MEMBER, booking.id, SUNDAY_NOON) == Refusal(Reason.NOT_OWNER)
    assert bookings.cancel(SMOKE, booking.id, SUNDAY_NOON) == Refusal(
        Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE
    )
    assert room_in(bookings, MEMBER, MONDAY).state is SpaceState.MINE


def test_a_room_booking_cannot_be_cancelled_twice(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, MONDAY, slot(10), slot(10))
    bookings.cancel(MEMBER, booking.id, SUNDAY_NOON)
    assert bookings.cancel(MEMBER, booking.id, SUNDAY_NOON) == Refusal(Reason.ALREADY_CANCELLED)


def test_cancelling_previews_the_room_booking(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, MONDAY, slot(10), slot(10))
    assert bookings.check_cancellation(MEMBER, booking.id, SUNDAY_NOON) == booking


def test_my_bookings_lists_room_and_desk_bookings_in_time_order(bookings: Bookings) -> None:
    later_room = booked(bookings, MEMBER, TUESDAY, slot(10), slot(10))
    earlier_room = booked(bookings, MEMBER, MONDAY, slot(15), slot(15))
    earliest_room = booked(bookings, MEMBER, MONDAY, slot(9), slot(9))
    desk = bookings.book_desk(MEMBER, "a1-d3", MONDAY, SUNDAY_NOON)
    assert isinstance(desk, DeskBooking)
    listed = bookings.list_bookings(MEMBER, SUNDAY_NOON)
    assert not isinstance(listed, Refusal)
    assert listed == (desk, earliest_room, earlier_room, later_room)


def test_a_cancelled_room_booking_stays_in_history(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, MONDAY, slot(10), slot(10))
    bookings.cancel(MEMBER, booking.id, SUNDAY_NOON)
    listed = bookings.list_bookings(MEMBER, SUNDAY_NOON)
    assert not isinstance(listed, Refusal)
    assert [(each.id, each.status) for each in listed] == [(booking.id, BookingStatus.CANCELLED)]


def test_a_past_room_booking_is_history(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, SUNDAY, slot(10), slot(10))
    later = fixed(at(2026, 11, 29, 14))
    listed = bookings.list_bookings(MEMBER, later)
    assert not isinstance(listed, Refusal)
    assert listed == (booking,)
    assert not booking.is_upcoming(later)
    assert booking.has_ended(later)
    assert booking.is_upcoming(SUNDAY_EARLY)


def test_check_room_booking_matches_booking_without_changing_anything(
    bookings: Bookings,
) -> None:
    fits = SlotRange(2, 3)
    assert bookings.check_room_booking(MEMBER, ROOM, MONDAY, fits, SUNDAY_NOON) is None
    booked(bookings, OTHER_MEMBER, MONDAY, 2, 3)
    clash = bookings.check_room_booking(MEMBER, ROOM, MONDAY, SlotRange(3, 4), SUNDAY_NOON)
    assert clash == Refusal(Reason.OVERLAP)
    long = bookings.check_room_booking(MEMBER, ROOM, MONDAY, SlotRange(0, 6), SUNDAY_NOON)
    assert long == Refusal(Reason.TOO_LONG)
    assert held(room_in(bookings, MEMBER, MONDAY)) == [2, 3]


def test_every_room_in_every_slot_round_trips_between_utc_and_dhaka(bookings: Bookings) -> None:
    for number in range(SLOT_COUNT):
        booking = booked(bookings, MEMBER, MONDAY, number, number)
        assert booking.starts_at.tzinfo is dt.UTC
        local_start = booking.starts_at.astimezone(DHAKA)
        assert local_start.date() == MONDAY
        assert slot_starting_at(local_start.time()) == number
        assert slot_ending_at(booking.ends_at.astimezone(DHAKA).time()) == number
        assert booking.starts_at == local_start.astimezone(dt.UTC)
        bookings.cancel(MEMBER, booking.id, SUNDAY_NOON)


@pytest.mark.parametrize("round_number", range(12))
def test_two_members_racing_for_overlapping_slots_get_exactly_one_booking(
    tmp_path: Path, layout: Layout, round_number: int
) -> None:
    database = tmp_path / "race.sqlite3"
    first = Bookings(database, layout)
    second = Bookings(database, layout)
    day = MONDAY + dt.timedelta(days=round_number)
    if day.weekday() in {4, 5}:
        day += dt.timedelta(days=2)
    start = threading.Barrier(2)
    results: dict[str, RoomBooking | Refusal] = {}

    def attempt(name: str, bookings: Bookings, member: Member, span: SlotRange) -> None:
        start.wait()
        results[name] = bookings.book_room(member, ROOM, day, span, SUNDAY_EARLY)

    threads = [
        threading.Thread(target=attempt, args=("first", first, MEMBER, SlotRange(2, 4))),
        threading.Thread(target=attempt, args=("second", second, OTHER_MEMBER, SlotRange(4, 6))),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    winners = [name for name, result in results.items() if isinstance(result, RoomBooking)]
    losers = [result for result in results.values() if isinstance(result, Refusal)]
    assert len(winners) == 1
    assert [loser.reason for loser in losers] == [Reason.OVERLAP]
    assert len(held(room_in(first, ADMIN, day))) == 3


class RoomStateMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.directory = Path(tempfile.mkdtemp())
        self.bookings = Bookings(self.directory / "devicedesk.sqlite3", load_layout())
        self.now = at(2026, 11, 29)
        self.active: dict[int, tuple[str, str, dt.date, int, int]] = {}
        self.cancelled: set[int] = set()
        self.made: dict[int, tuple[str, str, dt.date, int, int]] = {}

    def teardown(self) -> None:
        shutil.rmtree(self.directory, ignore_errors=True)

    def clock(self) -> dt.datetime:
        return self.now

    def today(self) -> dt.date:
        return self.now.astimezone(DHAKA).date()

    @initialize()
    def start_of_the_world(self) -> None:
        self.now = at(2026, 11, 29)

    @rule(
        days=st.integers(min_value=0, max_value=20),
        hour=st.sampled_from([0, 1, 5, 9, 10, 11, 12, 17, 18, 23]),
        minutes=st.sampled_from([0, 10, 30, 45]),
    )
    def move_the_clock(self, days: int, hour: int, minutes: int) -> None:
        self.now = at(2026, 11, 20) + dt.timedelta(days=days, hours=hour, minutes=minutes)

    @rule(
        actor=st.sampled_from(EVERY_ACTOR),
        room_id=st.sampled_from(ROOM_IDS),
        offset=st.integers(min_value=-2, max_value=16),
        start=st.integers(min_value=-1, max_value=SLOT_COUNT),
        length=st.integers(min_value=-1, max_value=6),
    )
    def book(self, actor: Actor, room_id: str, offset: int, start: int, length: int) -> None:
        date = self.today() + dt.timedelta(days=offset)
        end = start + length - 1
        owner = actor.id if not isinstance(actor, SmokePrincipal) else "smoke-principal"
        expected = self.expected(actor, owner, room_id, date=date, start=start, end=end)
        result = self.bookings.book_room(actor, room_id, date, SlotRange(start, end), self.clock)
        if expected is None:
            assert isinstance(result, RoomBooking), result
            self.active[result.id] = (owner, room_id, date, start, end)
            self.made[result.id] = (owner, room_id, date, start, end)
            self.the_booking_is_valid(result, start, end)
        else:
            assert isinstance(result, Refusal), (result, expected)
            assert result.reason is expected, (result, expected)

    def the_booking_is_valid(self, booking: RoomBooking, start: int, end: int) -> None:
        local_start = booking.starts_at.astimezone(DHAKA)
        local_end = booking.ends_at.astimezone(DHAKA)
        assert booking.starts_at.tzinfo == dt.UTC
        assert local_start.date() == booking.date == local_end.date()
        assert slot_starting_at(local_start.time()) == start
        assert slot_ending_at(local_end.time()) == end
        assert dt.timedelta(minutes=30) <= booking.ends_at - booking.starts_at
        assert booking.ends_at - booking.starts_at <= dt.timedelta(hours=2)
        assert dt.time(9) <= local_start.time() < local_end.time() <= dt.time(18)
        assert booking.date.weekday() not in {4, 5}
        assert booking.starts_at == local_start.astimezone(dt.UTC)

    @rule(actor=st.sampled_from(EVERY_ACTOR), booking_id=st.integers(min_value=1, max_value=30))
    def cancel(self, actor: Actor, booking_id: int) -> None:
        owner = actor.id if not isinstance(actor, SmokePrincipal) else "smoke-principal"
        expected = self.expected_cancellation(actor, owner, booking_id)
        result = self.bookings.cancel(actor, booking_id, self.clock)
        if expected is None:
            assert isinstance(result, RoomBooking), result
            assert result.status is BookingStatus.CANCELLED
            del self.active[booking_id]
            self.cancelled.add(booking_id)
            self.the_cancelled_slots_are_free_for_everyone_now(booking_id)
        else:
            assert result == Refusal(expected), (result, expected)

    def the_cancelled_slots_are_free_for_everyone_now(self, booking_id: int) -> None:
        _, _, date, start, end = self.made[booking_id]
        for viewer in PEOPLE:
            room = self.room(viewer, date)
            for number in range(start, end + 1):
                owned_elsewhere = any(
                    other_date == date and first <= number <= last
                    for _, _, other_date, first, last in self.active.values()
                )
                if not owned_elsewhere:
                    assert room.slots[number].state is SpaceState.FREE

    def expected_cancellation(self, actor: Actor, owner: str, booking_id: int) -> Reason | None:
        made = self.made.get(booking_id)
        if made is None:
            return Reason.UNKNOWN_BOOKING
        made_owner, _, date, _, end = made
        ends_at = at(date.year, date.month, date.day, 9) + dt.timedelta(minutes=30 * (end + 1))
        checks = (
            (isinstance(actor, SmokePrincipal), Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE),
            (
                made_owner != owner
                and not (isinstance(actor, Admin) and made_owner != SMOKE_PRINCIPAL_ID),
                Reason.NOT_OWNER,
            ),
            (booking_id in self.cancelled, Reason.ALREADY_CANCELLED),
            (self.now >= ends_at, Reason.BOOKING_ENDED),
        )
        return next((reason for violated, reason in checks if violated), None)

    def expected(
        self, actor: Actor, owner: str, room_id: str, *, date: dt.date, start: int, end: int
    ) -> Reason | None:
        today = self.today()
        starts = at(date.year, date.month, date.day, 9) + dt.timedelta(minutes=30 * start)
        checks = (
            (isinstance(actor, SmokePrincipal), Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE),
            (room_id != ROOM, Reason.UNKNOWN_SPACE),
            (not 0 <= start <= end < SLOT_COUNT, Reason.INVALID_SLOTS),
            (not today <= date <= today + dt.timedelta(days=14), Reason.OUTSIDE_WINDOW),
            (date.weekday() in {4, 5}, Reason.NOT_WORK_DAY),
            (end - start + 1 > 4, Reason.TOO_LONG),
            (self.now >= starts + dt.timedelta(minutes=30), Reason.SLOT_ENDED),
            (self.clashes(date, start, end), Reason.OVERLAP),
        )
        return next((reason for violated, reason in checks if violated), None)

    def clashes(self, date: dt.date, start: int, end: int) -> bool:
        return any(
            other_date == date and first <= end and start <= last
            for _, _, other_date, first, last in self.active.values()
        )

    def room(self, viewer: Actor, date: dt.date) -> RoomState:
        state = self.bookings.state_for_date(viewer, date, self.clock)
        assert isinstance(state, State)
        return next(space for space in state.spaces if isinstance(space, RoomState))

    @invariant()
    def no_slot_is_held_twice_and_every_viewer_agrees_with_the_model(self) -> None:
        dates = {date for _, _, date, _, _ in self.active.values()} | {self.today()}
        for date in dates:
            holders: dict[int, str] = {}
            for owner, _, held_date, first, last in self.active.values():
                if held_date != date:
                    continue
                for number in range(first, last + 1):
                    assert number not in holders
                    holders[number] = owner
            for viewer in PEOPLE:
                room = self.room(viewer, date)
                self.check_room(viewer, room, holders)

    def check_room(self, viewer: Member | Admin, room: RoomState, holders: dict[int, str]) -> None:
        assert len(room.slots) == SLOT_COUNT
        for number, shown in enumerate(room.slots):
            self.check_slot(viewer, shown, holders.get(number))
        states = {shown.state for shown in room.slots}
        if SpaceState.MINE in states:
            assert room.state is SpaceState.MINE
        elif states == {SpaceState.TAKEN}:
            assert room.state is SpaceState.TAKEN
        elif SpaceState.TAKEN in states:
            assert room.state is SpaceState.PARTLY_BOOKED
        else:
            assert room.state is SpaceState.FREE

    @staticmethod
    def check_slot(viewer: Member | Admin, shown: SlotState, holder: str | None) -> None:
        if holder is None:
            assert shown.state is SpaceState.FREE
            assert shown.owner is None
        elif holder == viewer.id:
            assert shown.state is SpaceState.MINE
            assert shown.owner is None
        else:
            assert shown.state is SpaceState.TAKEN
            assert shown.owner is not None

    @invariant()
    def a_members_listed_bookings_never_overlap_and_obey_the_rules(self) -> None:
        for person in PEOPLE:
            listed = self.bookings.list_bookings(person, self.clock)
            assert not isinstance(listed, Refusal)
            rooms = sorted(
                (
                    each
                    for each in listed
                    if isinstance(each, RoomBooking) and each.status is BookingStatus.ACTIVE
                ),
                key=lambda each: each.starts_at,
            )
            for earlier, later in itertools.pairwise(rooms):
                assert earlier.ends_at <= later.starts_at
            for each in rooms:
                self.the_booking_is_valid(
                    each,
                    slot_starting_at(each.starts_at.astimezone(DHAKA).time()) or 0,
                    slot_ending_at(each.ends_at.astimezone(DHAKA).time()) or 0,
                )


RoomStateMachine.TestCase.settings = settings(
    max_examples=40, stateful_step_count=30, deadline=None
)
TestRoomInvariants = RoomStateMachine.TestCase
