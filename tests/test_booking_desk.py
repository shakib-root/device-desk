import datetime as dt
import shutil
import sqlite3
import tempfile
import threading
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule

from devicedesk.booking import (
    SMOKE_PRINCIPAL_ID,
    Bookings,
    BookingStatus,
    Clock,
    DeskBooking,
    DeskState,
    Reason,
    Refusal,
    SpaceState,
    State,
    booking_window,
    in_booking_window,
    initials_of,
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
FRIDAY = dt.date(2026, 12, 4)
SATURDAY = dt.date(2026, 12, 5)
DAY_FOURTEEN = dt.date(2026, 12, 13)
DAY_FIFTEEN = dt.date(2026, 12, 14)
HALL_DESK = "a1-d3"
OTHER_DESK = "a1-d4"
SQUARE_DESK = "a2-d1"
SMOKE_DESK = "smoke-d1"
DESK_IDS = (
    *(desk.id for area in load_layout().areas for desk in area.desks),
    SMOKE_DESK,
    "mr1",
    "nowhere",
)


def at(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> dt.datetime:
    return dt.datetime(year, month, day, hour, minute, tzinfo=DHAKA)


def fixed(instant: dt.datetime) -> Clock:
    return lambda: instant


SUNDAY_NOON = fixed(at(2026, 11, 29))
DHAKA_MONDAY_00_30 = fixed(dt.datetime(2026, 11, 29, 18, 30, tzinfo=dt.UTC))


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


def refused(
    bookings: Bookings, actor: Actor, desk: str, date: dt.date, clock: Clock = SUNDAY_NOON
) -> Refusal:
    result = bookings.book_desk(actor, desk, date, clock)
    assert isinstance(result, Refusal), result
    return result


def desk_in(
    bookings: Bookings, actor: Actor, desk: str, date: dt.date, clock: Clock = SUNDAY_NOON
) -> DeskState:
    state = bookings.state_for_date(actor, date, clock)
    assert isinstance(state, State)
    found = [space for space in state.spaces if isinstance(space, DeskState) and space.id == desk]
    assert len(found) == 1
    return found[0]


def test_a_booked_desk_is_a_desk_booking_owned_by_the_actor(bookings: Bookings) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    assert booking.owner_id == MEMBER.id
    assert booking.desk_id == HALL_DESK
    assert booking.date == MONDAY
    assert booking.status is BookingStatus.ACTIVE


def test_the_booking_survives_reopening_the_database(database: Path, layout: Layout) -> None:
    booked(Bookings(database, layout), MEMBER, HALL_DESK, MONDAY)
    reopened = Bookings(database, layout)
    assert desk_in(reopened, MEMBER, HALL_DESK, MONDAY).state is SpaceState.MINE


def test_the_owner_sees_the_desk_as_mine(bookings: Bookings) -> None:
    booked(bookings, MEMBER, HALL_DESK, MONDAY)
    mine = desk_in(bookings, MEMBER, HALL_DESK, MONDAY)
    assert mine.state is SpaceState.MINE
    assert mine.owner is None


def test_everyone_else_sees_the_desk_as_taken_with_the_owners_initials_and_name(
    bookings: Bookings,
) -> None:
    booked(bookings, MEMBER, HALL_DESK, MONDAY)
    for viewer in (OTHER_MEMBER, ADMIN):
        taken = desk_in(bookings, viewer, HALL_DESK, MONDAY)
        assert taken.state is SpaceState.TAKEN
        assert taken.owner is not None
        assert taken.owner.initials == "RK"
        assert taken.owner.name == "Rahim Khan"


def test_a_booking_changes_only_its_own_desk_and_date(bookings: Bookings) -> None:
    booked(bookings, MEMBER, HALL_DESK, MONDAY)
    assert desk_in(bookings, OTHER_MEMBER, HALL_DESK, TUESDAY).state is SpaceState.FREE
    assert desk_in(bookings, OTHER_MEMBER, OTHER_DESK, MONDAY).state is SpaceState.FREE


def test_a_taken_desk_is_refused_as_desk_taken(bookings: Bookings) -> None:
    booked(bookings, MEMBER, HALL_DESK, MONDAY)
    result = refused(bookings, OTHER_MEMBER, HALL_DESK, MONDAY)
    assert result.reason is Reason.DESK_TAKEN
    assert desk_in(bookings, MEMBER, HALL_DESK, MONDAY).state is SpaceState.MINE


def test_a_second_desk_on_the_same_day_is_refused_with_a_link_to_the_existing_booking(
    bookings: Bookings,
) -> None:
    first = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    result = refused(bookings, MEMBER, OTHER_DESK, MONDAY)
    assert result.reason is Reason.ALREADY_BOOKED_THAT_DAY
    assert result.existing == first
    assert desk_in(bookings, OTHER_MEMBER, OTHER_DESK, MONDAY).state is SpaceState.FREE


def test_booking_the_same_desk_twice_says_you_already_hold_a_desk(bookings: Bookings) -> None:
    first = booked(bookings, MEMBER, HALL_DESK, MONDAY)
    result = refused(bookings, MEMBER, HALL_DESK, MONDAY)
    assert result.reason is Reason.ALREADY_BOOKED_THAT_DAY
    assert result.existing == first


def test_one_member_can_hold_a_desk_on_different_days(bookings: Bookings) -> None:
    booked(bookings, MEMBER, HALL_DESK, MONDAY)
    booked(bookings, MEMBER, HALL_DESK, TUESDAY)


def test_different_members_can_hold_different_desks_on_the_same_day(bookings: Bookings) -> None:
    booked(bookings, MEMBER, HALL_DESK, MONDAY)
    booked(bookings, OTHER_MEMBER, OTHER_DESK, MONDAY)
    booked(bookings, ADMIN, SQUARE_DESK, MONDAY)


def test_an_admin_books_a_desk_for_themselves(bookings: Bookings) -> None:
    assert booked(bookings, ADMIN, HALL_DESK, MONDAY).owner_id == ADMIN.id


@pytest.mark.parametrize(("hour", "minute"), [(0, 5), (9, 0), (12, 0), (17, 59), (23, 59)])
def test_today_is_bookable_at_every_hour(
    tmp_path: Path, layout: Layout, hour: int, minute: int
) -> None:
    bookings = Bookings(tmp_path / "devicedesk.sqlite3", layout)
    booked(bookings, MEMBER, HALL_DESK, SUNDAY, fixed(at(2026, 11, 29, hour, minute)))


def test_the_booking_window_starts_on_the_dhaka_date_not_the_utc_date(bookings: Bookings) -> None:
    refusal = refused(bookings, MEMBER, HALL_DESK, SUNDAY, DHAKA_MONDAY_00_30)
    assert refusal.reason is Reason.OUTSIDE_WINDOW


def test_the_booking_window_ends_on_the_dhaka_date_plus_fourteen_not_the_utc_date_plus_fourteen(
    bookings: Bookings,
) -> None:
    booking = booked(bookings, MEMBER, HALL_DESK, DAY_FIFTEEN, DHAKA_MONDAY_00_30)
    assert booking.date == DAY_FIFTEEN


def test_the_read_model_is_read_only_before_the_dhaka_date(bookings: Bookings) -> None:
    state = bookings.state_for_date(MEMBER, SUNDAY, DHAKA_MONDAY_00_30)
    assert isinstance(state, State)
    assert state.readonly is True


def test_the_read_model_is_open_on_the_dhaka_date_plus_fourteen(bookings: Bookings) -> None:
    state = bookings.state_for_date(MEMBER, DAY_FIFTEEN, DHAKA_MONDAY_00_30)
    assert isinstance(state, State)
    assert state.readonly is False


def test_the_booking_window_is_today_to_today_plus_fourteen_inclusive() -> None:
    assert booking_window(SUNDAY_NOON) == (SUNDAY, DAY_FOURTEEN)
    assert booking_window(DHAKA_MONDAY_00_30) == (MONDAY, DAY_FIFTEEN)


@pytest.mark.parametrize(
    ("date", "inside"),
    [
        (SUNDAY - dt.timedelta(days=1), False),
        (SUNDAY, True),
        (DAY_FOURTEEN, True),
        (DAY_FOURTEEN + dt.timedelta(days=1), False),
    ],
)
def test_the_window_edges_agree_between_booking_and_the_read_model(
    bookings: Bookings, date: dt.date, inside: bool
) -> None:
    state = bookings.state_for_date(MEMBER, date, SUNDAY_NOON)
    assert isinstance(state, State)
    assert state.readonly is not inside
    assert in_booking_window(date, SUNDAY_NOON) is inside
    outcome = bookings.check_desk_booking(MEMBER, HALL_DESK, date, SUNDAY_NOON)
    if inside:
        assert outcome is None
    else:
        assert outcome == Refusal(Reason.OUTSIDE_WINDOW)


def test_yesterday_is_outside_the_booking_window(bookings: Bookings) -> None:
    tuesday = fixed(at(2026, 12, 1))
    assert refused(bookings, MEMBER, HALL_DESK, MONDAY, tuesday).reason is Reason.OUTSIDE_WINDOW


def test_day_fourteen_is_inside_the_booking_window(bookings: Bookings) -> None:
    booked(bookings, MEMBER, HALL_DESK, DAY_FOURTEEN)


def test_day_fifteen_is_outside_the_booking_window(bookings: Bookings) -> None:
    assert refused(bookings, MEMBER, HALL_DESK, DAY_FIFTEEN).reason is Reason.OUTSIDE_WINDOW


def test_a_friday_is_not_a_work_day(bookings: Bookings) -> None:
    assert refused(bookings, MEMBER, HALL_DESK, FRIDAY).reason is Reason.NOT_WORK_DAY


def test_a_saturday_is_not_a_work_day(bookings: Bookings) -> None:
    assert refused(bookings, MEMBER, HALL_DESK, SATURDAY).reason is Reason.NOT_WORK_DAY


@pytest.mark.parametrize("date", [dt.date(2026, 11, 29) + dt.timedelta(days=n) for n in range(15)])
def test_only_sunday_to_thursday_inside_the_window_can_be_booked(
    tmp_path: Path, layout: Layout, date: dt.date
) -> None:
    bookings = Bookings(tmp_path / "devicedesk.sqlite3", layout)
    result = bookings.book_desk(MEMBER, HALL_DESK, date, SUNDAY_NOON)
    if date.weekday() in {4, 5}:
        assert result == Refusal(Reason.NOT_WORK_DAY)
    else:
        assert isinstance(result, DeskBooking)


def test_an_unknown_desk_is_refused(bookings: Bookings) -> None:
    assert refused(bookings, MEMBER, "a9-d9", MONDAY).reason is Reason.UNKNOWN_SPACE


def test_a_meeting_room_is_not_a_desk(bookings: Bookings) -> None:
    assert refused(bookings, MEMBER, "mr1", MONDAY).reason is Reason.UNKNOWN_SPACE


def test_members_and_admins_can_never_book_the_smoke_test_desk(bookings: Bookings) -> None:
    for person in PEOPLE:
        assert refused(bookings, person, SMOKE_DESK, MONDAY).reason is Reason.UNKNOWN_SPACE


def test_the_smoke_principal_books_the_smoke_test_desk(bookings: Bookings) -> None:
    booking = booked(bookings, SMOKE, SMOKE_DESK, MONDAY)
    assert booking.desk_id == SMOKE_DESK


def test_the_smoke_principal_can_book_nothing_else(bookings: Bookings) -> None:
    for desk in (HALL_DESK, SQUARE_DESK, "mr1", "a9-d9"):
        result = refused(bookings, SMOKE, desk, MONDAY)
        assert result.reason is Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE


def test_the_smoke_test_desk_stays_hidden_even_when_booked(
    bookings: Bookings, layout: Layout
) -> None:
    booked(bookings, SMOKE, SMOKE_DESK, MONDAY)
    for person in PEOPLE:
        state = bookings.state_for_date(person, MONDAY, SUNDAY_NOON)
        assert isinstance(state, State)
        assert tuple(space.id for space in state.spaces) == layout.visible_space_ids
        assert {space.state for space in state.spaces} == {SpaceState.FREE}


def test_a_clock_without_a_time_zone_is_refused(bookings: Bookings) -> None:
    naive = fixed(dt.datetime.fromisoformat("2026-11-29T12:00:00"))
    with pytest.raises(ValueError, match="time zone"):
        bookings.book_desk(MEMBER, HALL_DESK, MONDAY, naive)


def test_checking_a_booking_changes_nothing(bookings: Bookings) -> None:
    assert bookings.check_desk_booking(MEMBER, HALL_DESK, MONDAY, SUNDAY_NOON) is None
    assert desk_in(bookings, MEMBER, HALL_DESK, MONDAY).state is SpaceState.FREE
    booked(bookings, OTHER_MEMBER, HALL_DESK, MONDAY)
    assert bookings.check_desk_booking(MEMBER, HALL_DESK, MONDAY, SUNDAY_NOON) == Refusal(
        Reason.DESK_TAKEN
    )


def test_the_database_itself_allows_one_active_booking_per_desk_per_date(
    bookings: Bookings, database: Path
) -> None:
    booked(bookings, MEMBER, HALL_DESK, MONDAY)
    with closing(sqlite3.connect(database)) as connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO bookings (kind, space_id, owner_id, local_date, status, created_at) "
            "VALUES ('desk', ?, 'someone-else', ?, 'active', 'now')",
            (HALL_DESK, MONDAY.isoformat()),
        )


def test_the_database_itself_allows_one_active_desk_per_member_per_date(
    bookings: Bookings, database: Path
) -> None:
    booked(bookings, MEMBER, HALL_DESK, MONDAY)
    with closing(sqlite3.connect(database)) as connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO bookings (kind, space_id, owner_id, local_date, status, created_at) "
            "VALUES ('desk', ?, ?, ?, 'active', 'now')",
            (OTHER_DESK, MEMBER.id, MONDAY.isoformat()),
        )


def test_the_database_lets_a_cancelled_booking_share_a_desk_and_date(
    bookings: Bookings, database: Path
) -> None:
    booked(bookings, MEMBER, HALL_DESK, MONDAY)
    with closing(sqlite3.connect(database)) as connection:
        connection.execute(
            "INSERT INTO bookings (kind, space_id, owner_id, local_date, status, created_at) "
            "VALUES ('desk', ?, 'someone-else', ?, 'cancelled', 'now')",
            (HALL_DESK, MONDAY.isoformat()),
        )
        connection.commit()


@pytest.mark.parametrize("round_number", range(12))
def test_two_members_racing_for_one_desk_get_exactly_one_booking(
    database: Path, layout: Layout, round_number: int
) -> None:
    first = Bookings(database, layout)
    second = Bookings(database, layout)
    day = SUNDAY + dt.timedelta(days=round_number)
    if day.weekday() in {4, 5}:
        day += dt.timedelta(days=2)
    start = threading.Barrier(2)
    results: dict[str, DeskBooking | Refusal] = {}

    def attempt(name: str, bookings: Bookings, member: Member) -> Callable[[], None]:
        def run() -> None:
            start.wait()
            results[name] = bookings.book_desk(member, HALL_DESK, day, SUNDAY_NOON)

        return run

    threads = [
        threading.Thread(target=attempt("first", first, MEMBER)),
        threading.Thread(target=attempt("second", second, OTHER_MEMBER)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    winners = [name for name, result in results.items() if isinstance(result, DeskBooking)]
    losers = [result for result in results.values() if isinstance(result, Refusal)]
    assert len(winners) == 1
    assert [loser.reason for loser in losers] == [Reason.DESK_TAKEN]


def test_initials_use_the_first_and_last_name() -> None:
    assert initials_of("Rahim Khan") == "RK"
    assert initials_of("  sara   binte  jahan ") == "SJ"


def test_initials_of_a_single_name_use_its_first_two_letters() -> None:
    assert initials_of("member") == "ME"
    assert initials_of("x") == "X"


def test_initials_of_a_blank_name_are_a_question_mark() -> None:
    assert initials_of("   ") == "?"


class DeskStateMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.directory = Path(tempfile.mkdtemp())
        self.layout = load_layout()
        self.bookings = Bookings(self.directory / "devicedesk.sqlite3", self.layout)
        self.now = at(2026, 11, 29)
        self.holders: dict[tuple[str, dt.date], str] = {}
        self.days: dict[tuple[str, dt.date], str] = {}
        self.made: dict[int, tuple[str, str, dt.date]] = {}
        self.ended_by_cancelling: set[int] = set()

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
        hour=st.sampled_from([0, 1, 5, 6, 12, 17, 18, 23]),
        minutes=st.sampled_from([0, 15, 30, 45]),
    )
    def move_the_clock(self, days: int, hour: int, minutes: int) -> None:
        self.now = at(2026, 11, 20) + dt.timedelta(days=days, hours=hour, minutes=minutes)

    @rule(
        actor=st.sampled_from(EVERY_ACTOR),
        desk_id=st.sampled_from(DESK_IDS),
        offset=st.integers(min_value=-3, max_value=17),
    )
    def book(self, actor: Actor, desk_id: str, offset: int) -> None:
        date = self.today() + dt.timedelta(days=offset)
        owner = SMOKE_PRINCIPAL_ID if isinstance(actor, SmokePrincipal) else actor.id
        expected = self.expected(actor, owner, desk_id, date)
        result = self.bookings.book_desk(actor, desk_id, date, self.clock)
        if expected is None:
            assert isinstance(result, DeskBooking), result
            self.holders[desk_id, date] = owner
            self.days[owner, date] = desk_id
            self.made[result.id] = (owner, desk_id, date)
        else:
            assert isinstance(result, Refusal), result
            assert result.reason is expected, (result, expected)
            if expected is Reason.ALREADY_BOOKED_THAT_DAY:
                assert isinstance(result.existing, DeskBooking)
                assert result.existing.owner_id == owner
                assert result.existing.date == date
                assert result.existing.desk_id == self.days[owner, date]
            else:
                assert result.existing is None

    @rule(actor=st.sampled_from(EVERY_ACTOR), booking_id=st.integers(min_value=1, max_value=30))
    def cancel(self, actor: Actor, booking_id: int) -> None:
        owner = SMOKE_PRINCIPAL_ID if isinstance(actor, SmokePrincipal) else actor.id
        expected = self.expected_cancellation(actor, owner, booking_id)
        result = self.bookings.cancel(actor, booking_id, self.clock)
        preview = self.bookings.check_cancellation(actor, booking_id, self.clock)
        if expected is None:
            assert isinstance(result, DeskBooking), result
            assert result.status is BookingStatus.CANCELLED
            assert result.id == booking_id
            made_owner, desk_id, date = self.made[booking_id]
            del self.holders[desk_id, date]
            del self.days[made_owner, date]
            self.ended_by_cancelling.add(booking_id)
            self.the_cancelled_desk_is_free_for_everyone_now(desk_id, date)
        else:
            assert result == Refusal(expected), (result, expected)
            assert preview == Refusal(expected), (preview, expected)

    def the_cancelled_desk_is_free_for_everyone_now(self, desk_id: str, date: dt.date) -> None:
        if desk_id == self.layout.smoke_test_desk.id:
            return
        for viewer in PEOPLE:
            state = self.bookings.state_for_date(viewer, date, self.clock)
            assert isinstance(state, State)
            desk = next(
                space
                for space in state.spaces
                if isinstance(space, DeskState) and space.id == desk_id
            )
            assert desk.state is SpaceState.FREE
            assert desk.owner is None

    def expected_cancellation(self, actor: Actor, owner: str, booking_id: int) -> Reason | None:
        made = self.made.get(booking_id)
        if made is None:
            return Reason.UNKNOWN_BOOKING
        made_owner, desk_id, date = made
        checks = (
            (
                isinstance(actor, SmokePrincipal) and desk_id != self.layout.smoke_test_desk.id,
                Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE,
            ),
            (
                made_owner != owner
                and not (isinstance(actor, Admin) and made_owner != SMOKE_PRINCIPAL_ID),
                Reason.NOT_OWNER,
            ),
            (booking_id in self.ended_by_cancelling, Reason.ALREADY_CANCELLED),
            (date < self.today(), Reason.BOOKING_ENDED),
        )
        return next((reason for violated, reason in checks if violated), None)

    @invariant()
    def only_active_bookings_appear_in_a_members_upcoming_list(self) -> None:
        for person in PEOPLE:
            listed = self.bookings.list_bookings(person, self.clock)
            assert not isinstance(listed, Refusal)
            upcoming = [booking for booking in listed if booking.is_upcoming(self.clock)]
            wanted = {
                booking_id
                for booking_id, (owner, _, date) in self.made.items()
                if owner == person.id
                and booking_id not in self.ended_by_cancelling
                and date >= self.today()
            }
            assert {booking.id for booking in upcoming} == wanted
            assert listed[: len(upcoming)] == tuple(upcoming)
            assert [booking.date for booking in upcoming] == sorted(
                booking.date for booking in upcoming
            )

    def expected(self, actor: Actor, owner: str, desk_id: str, date: dt.date) -> Reason | None:
        smoke_desk = self.layout.smoke_test_desk.id
        today = self.today()
        checks = (
            (
                isinstance(actor, SmokePrincipal) and desk_id != smoke_desk,
                Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE,
            ),
            (
                not isinstance(actor, SmokePrincipal) and desk_id in {smoke_desk, "mr1", "nowhere"},
                Reason.UNKNOWN_SPACE,
            ),
            (not today <= date <= today + dt.timedelta(days=14), Reason.OUTSIDE_WINDOW),
            (date.weekday() in {4, 5}, Reason.NOT_WORK_DAY),
            ((owner, date) in self.days, Reason.ALREADY_BOOKED_THAT_DAY),
            ((desk_id, date) in self.holders, Reason.DESK_TAKEN),
        )
        return next((reason for violated, reason in checks if violated), None)

    @invariant()
    def every_viewer_sees_the_same_bookings_from_their_own_side(self) -> None:
        dates = {date for _, date in self.holders} | {self.today()}
        for date in dates:
            for viewer in EVERY_ACTOR:
                result = self.bookings.state_for_date(viewer, date, self.clock)
                if isinstance(viewer, SmokePrincipal):
                    assert isinstance(result, Refusal)
                    continue
                assert isinstance(result, State)
                assert tuple(space.id for space in result.spaces) == self.layout.visible_space_ids
                self.check_desks(viewer, date, result)

    def check_desks(self, viewer: Member | Admin, date: dt.date, state: State) -> None:
        for space in state.spaces:
            if not isinstance(space, DeskState):
                continue
            holder = self.holders.get((space.id, date))
            if holder is None:
                assert space.state is SpaceState.FREE
                assert space.owner is None
            elif holder == viewer.id:
                assert space.state is SpaceState.MINE
                assert space.owner is None
            else:
                holder_name = next(person.name for person in PEOPLE if person.id == holder)
                assert space.state is SpaceState.TAKEN
                assert space.owner is not None
                assert space.owner.name == holder_name
                assert space.owner.initials == initials_of(holder_name)

    @invariant()
    def the_app_never_shows_a_member_two_desks_or_a_desk_two_holders(self) -> None:
        visible = set(self.layout.visible_space_ids)
        dates = {date for _, date in self.holders} | {self.today()}
        for date in dates:
            held_on_date = {
                desk_id
                for (desk_id, held_date) in self.holders
                if held_date == date and desk_id in visible
            }
            for viewer in PEOPLE:
                result = self.bookings.state_for_date(viewer, date, self.clock)
                assert isinstance(result, State)
                desks = [space for space in result.spaces if isinstance(space, DeskState)]
                mine = [desk.id for desk in desks if desk.state is SpaceState.MINE]
                taken = [desk.id for desk in desks if desk.state is SpaceState.TAKEN]
                assert len(mine) <= 1
                assert len(mine) + len(taken) == len(held_on_date)
                assert {*mine, *taken} == held_on_date


DeskStateMachine.TestCase.settings = settings(
    max_examples=40, stateful_step_count=30, deadline=None
)
TestDeskInvariants = DeskStateMachine.TestCase
