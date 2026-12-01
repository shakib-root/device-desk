import datetime as dt
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path

from devicedesk.booking._clock import Clock, in_booking_window, local_today
from devicedesk.booking._records import (
    SMOKE_PRINCIPAL_ID,
    BookingStatus,
    Canceller,
    DeskBooking,
)
from devicedesk.booking._schema import connect, migrate
from devicedesk.booking._state import (
    DeskState,
    Owner,
    Reason,
    Refusal,
    RoomState,
    SlotState,
    SpaceState,
    State,
    initials_of,
)
from devicedesk.identity import Actor, SmokePrincipal
from devicedesk.layout import Layout

FRIDAY = 4
SATURDAY = 5
FIRST_SLOT_START = dt.time(9, 0)
LAST_SLOT_END = dt.time(18, 0)
SLOT_LENGTH = dt.timedelta(minutes=30)
ANY_DATE = dt.date(2000, 1, 1)


def _slot_times() -> tuple[tuple[dt.time, dt.time], ...]:
    slots: list[tuple[dt.time, dt.time]] = []
    start = dt.datetime.combine(ANY_DATE, FIRST_SLOT_START)
    last_end = dt.datetime.combine(ANY_DATE, LAST_SLOT_END)
    while start < last_end:
        end = start + SLOT_LENGTH
        slots.append((start.time(), end.time()))
        start = end
    return tuple(slots)


SLOT_TIMES = _slot_times()


def is_work_day(date: dt.date) -> bool:
    return date.weekday() not in {FRIDAY, SATURDAY}


def _owner_id(actor: Actor) -> str:
    return SMOKE_PRINCIPAL_ID if isinstance(actor, SmokePrincipal) else actor.id


def _desk_booking(row: tuple[int, str, str, str, str, str | None]) -> DeskBooking:
    identifier, owner_id, desk_id, local_date, status, cancelled_by = row
    return DeskBooking(
        id=identifier,
        owner_id=owner_id,
        desk_id=desk_id,
        date=dt.date.fromisoformat(local_date),
        status=BookingStatus(status),
        cancelled_by=None if cancelled_by is None else Canceller(cancelled_by),
    )


def _newest_first(booking: DeskBooking) -> tuple[dt.date, int]:
    return booking.date, booking.id


def _find_booking(connection: sqlite3.Connection, booking_id: int) -> DeskBooking | None:
    row = connection.execute(
        "SELECT id, owner_id, space_id, local_date, status, cancelled_by FROM bookings "
        "WHERE kind = 'desk' AND id = ?",
        (booking_id,),
    ).fetchone()
    return None if row is None else _desk_booking(row)


class Bookings:
    def __init__(self, database: Path, layout: Layout) -> None:
        self._database = database
        self._layout = layout
        self._desk_ids = frozenset(desk.id for area in layout.areas for desk in area.desks)
        self._smoke_desk_id = layout.smoke_test_desk.id
        migrate(database)

    def state_for_date(self, actor: Actor, date: dt.date, clock: Clock) -> State | Refusal:
        if isinstance(actor, SmokePrincipal):
            return Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        held = self._held_desks(date)
        desks = tuple(
            self._desk_state(desk.id, area.id, desk.label, actor.id, held)
            for area in self._layout.areas
            for desk in area.desks
        )
        rooms = tuple(
            RoomState(
                id=room.id,
                label=room.label,
                capacity=room.capacity,
                state=SpaceState.FREE,
                slots=tuple(SlotState(start, end, SpaceState.FREE) for start, end in SLOT_TIMES),
            )
            for room in self._layout.meeting_rooms.rooms
        )
        return State(
            date=date, readonly=not in_booking_window(date, clock), spaces=(*desks, *rooms)
        )

    def check_desk_booking(
        self, actor: Actor, desk_id: str, date: dt.date, clock: Clock
    ) -> Refusal | None:
        refusal = self._refusal_before_reading_bookings(actor, desk_id, date, clock)
        if refusal is not None:
            return refusal
        with closing(connect(self._database)) as connection:
            return _conflict(connection, _owner_id(actor), desk_id, date)

    def book_desk(
        self, actor: Actor, desk_id: str, date: dt.date, clock: Clock
    ) -> DeskBooking | Refusal:
        refusal = self._refusal_before_reading_bookings(actor, desk_id, date, clock)
        if refusal is not None:
            return refusal
        owner_id = _owner_id(actor)
        now = clock().astimezone(dt.UTC).isoformat()
        with self._write_transaction() as connection:
            conflict = _conflict(connection, owner_id, desk_id, date)
            if conflict is not None:
                return conflict
            if not isinstance(actor, SmokePrincipal):
                connection.execute(
                    "INSERT INTO members (id, email, display_name, last_seen) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT (id) DO UPDATE SET email = excluded.email, "
                    "display_name = excluded.display_name, last_seen = excluded.last_seen",
                    (actor.id, actor.email, actor.name, now),
                )
            cursor = connection.execute(
                "INSERT INTO bookings (kind, space_id, owner_id, local_date, status, created_at) "
                "VALUES ('desk', ?, ?, ?, 'active', ?)",
                (desk_id, owner_id, date.isoformat(), now),
            )
            identifier = cursor.lastrowid
        if identifier is None:
            raise RuntimeError("SQLite didn't report the new Booking's id.")
        return DeskBooking(
            id=identifier,
            owner_id=owner_id,
            desk_id=desk_id,
            date=date,
            status=BookingStatus.ACTIVE,
        )

    def check_cancellation(
        self, actor: Actor, booking_id: int, clock: Clock
    ) -> DeskBooking | Refusal:
        local_today(clock)
        with closing(connect(self._database)) as connection:
            return self._cancellable(actor, _find_booking(connection, booking_id), clock)

    def cancel(self, actor: Actor, booking_id: int, clock: Clock) -> DeskBooking | Refusal:
        local_today(clock)
        now = clock().astimezone(dt.UTC).isoformat()
        with self._write_transaction() as connection:
            allowed = self._cancellable(actor, _find_booking(connection, booking_id), clock)
            if isinstance(allowed, Refusal):
                return allowed
            connection.execute(
                "UPDATE bookings SET status = 'cancelled', cancelled_by = ?, cancelled_at = ? "
                "WHERE id = ? AND status = 'active'",
                (Canceller.OWNER.value, now, booking_id),
            )
        return replace(allowed, status=BookingStatus.CANCELLED, cancelled_by=Canceller.OWNER)

    def list_bookings(self, actor: Actor, clock: Clock) -> tuple[DeskBooking, ...] | Refusal:
        if isinstance(actor, SmokePrincipal):
            return Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        local_today(clock)
        with closing(connect(self._database)) as connection:
            rows = connection.execute(
                "SELECT id, owner_id, space_id, local_date, status, cancelled_by FROM bookings "
                "WHERE kind = 'desk' AND owner_id = ?",
                (actor.id,),
            ).fetchall()
        everything = [_desk_booking(row) for row in rows]
        upcoming = sorted(
            (booking for booking in everything if booking.is_upcoming(clock)), key=_newest_first
        )
        history = sorted(
            (booking for booking in everything if not booking.is_upcoming(clock)),
            key=_newest_first,
            reverse=True,
        )
        return (*upcoming, *history)

    def _cancellable(
        self, actor: Actor, booking: DeskBooking | None, clock: Clock
    ) -> DeskBooking | Refusal:
        if booking is None:
            return Refusal(Reason.UNKNOWN_BOOKING)
        if isinstance(actor, SmokePrincipal) and booking.desk_id != self._smoke_desk_id:
            return Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        if booking.owner_id != _owner_id(actor):
            return Refusal(Reason.NOT_OWNER)
        if booking.status is BookingStatus.CANCELLED:
            return Refusal(Reason.ALREADY_CANCELLED)
        if booking.has_ended(clock):
            return Refusal(Reason.BOOKING_ENDED)
        return booking

    def _refusal_before_reading_bookings(
        self, actor: Actor, desk_id: str, date: dt.date, clock: Clock
    ) -> Refusal | None:
        if isinstance(actor, SmokePrincipal):
            if desk_id != self._smoke_desk_id:
                return Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        elif desk_id not in self._desk_ids:
            return Refusal(Reason.UNKNOWN_SPACE)
        if not in_booking_window(date, clock):
            return Refusal(Reason.OUTSIDE_WINDOW)
        if not is_work_day(date):
            return Refusal(Reason.NOT_WORK_DAY)
        return None

    def _held_desks(self, date: dt.date) -> dict[str, tuple[str, str]]:
        with closing(connect(self._database)) as connection:
            rows = connection.execute(
                "SELECT b.space_id, b.owner_id, COALESCE(m.display_name, '') "
                "FROM bookings b LEFT JOIN members m ON m.id = b.owner_id "
                "WHERE b.kind = 'desk' AND b.status = 'active' AND b.local_date = ?",
                (date.isoformat(),),
            ).fetchall()
        return {str(desk_id): (str(owner), str(name)) for desk_id, owner, name in rows}

    @staticmethod
    def _desk_state(
        desk_id: str, area_id: str, label: str, viewer_id: str, held: dict[str, tuple[str, str]]
    ) -> DeskState:
        holder = held.get(desk_id)
        if holder is None:
            return DeskState(desk_id, area_id, label, SpaceState.FREE, None)
        owner_id, name = holder
        if owner_id == viewer_id:
            return DeskState(desk_id, area_id, label, SpaceState.MINE, None)
        owner = Owner(initials=initials_of(name), name=name)
        return DeskState(desk_id, area_id, label, SpaceState.TAKEN, owner)

    @contextmanager
    def _write_transaction(self) -> Generator[sqlite3.Connection]:
        connection = connect(self._database)
        try:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")
        finally:
            connection.close()


def _conflict(
    connection: sqlite3.Connection, owner_id: str, desk_id: str, date: dt.date
) -> Refusal | None:
    own = connection.execute(
        "SELECT id, owner_id, space_id, local_date, status, cancelled_by FROM bookings "
        "WHERE kind = 'desk' AND status = 'active' AND owner_id = ? AND local_date = ?",
        (owner_id, date.isoformat()),
    ).fetchone()
    if own is not None:
        return Refusal(Reason.ALREADY_BOOKED_THAT_DAY, _desk_booking(own))
    taken = connection.execute(
        "SELECT 1 FROM bookings "
        "WHERE kind = 'desk' AND status = 'active' AND space_id = ? AND local_date = ?",
        (desk_id, date.isoformat()),
    ).fetchone()
    if taken is not None:
        return Refusal(Reason.DESK_TAKEN)
    return None
