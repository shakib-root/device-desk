import datetime as dt
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import replace
from pathlib import Path

from devicedesk.booking._blocks import (
    OFFICE_SCOPE,
    Block,
    BlockPreview,
    active_blocks,
    blocked_scopes,
    cancel_by_admin,
    find_block,
    insert_block,
    mark_lifted,
    overlapping,
    space_is_blocked,
)
from devicedesk.booking._clock import Clock, in_booking_window, local_today
from devicedesk.booking._holds import DayHolds, day_holds, held_on
from devicedesk.booking._records import (
    SMOKE_PRINCIPAL_ID,
    Booking,
    BookingStatus,
    Canceller,
    DeskBooking,
    RoomBooking,
)
from devicedesk.booking._rooms import held_rooms, room_conflict, room_state
from devicedesk.booking._rows import booking_from_row
from devicedesk.booking._schema import connect, migrate
from devicedesk.booking._slots import (
    MAX_SLOTS_PER_BOOKING,
    SlotRange,
)
from devicedesk.booking._state import (
    DeskState,
    Owner,
    Reason,
    Refusal,
    SpaceState,
    State,
    initials_of,
)
from devicedesk.identity import Actor, Admin, SmokePrincipal
from devicedesk.layout import Layout

FRIDAY = 4
SATURDAY = 5


def is_work_day(date: dt.date) -> bool:
    return date.weekday() not in {FRIDAY, SATURDAY}


def _owner_id(actor: Actor) -> str:
    return SMOKE_PRINCIPAL_ID if isinstance(actor, SmokePrincipal) else actor.id


def _may_cancel(actor: Actor, booking: Booking) -> bool:
    if booking.owner_id == _owner_id(actor):
        return True
    return isinstance(actor, Admin) and booking.owner_id != SMOKE_PRINCIPAL_ID


def _canceller(actor: Actor, booking: Booking) -> Canceller:
    return Canceller.OWNER if booking.owner_id == _owner_id(actor) else Canceller.ADMIN


def _newest_first(booking: Booking) -> tuple[dt.datetime, int]:
    return booking.begins_at, booking.id


def _find_booking(connection: sqlite3.Connection, booking_id: int) -> Booking | None:
    row = connection.execute(
        "SELECT id, kind, owner_id, space_id, local_date, starts_at, ends_at, status, "
        "cancelled_by FROM bookings WHERE id = ?",
        (booking_id,),
    ).fetchone()
    return None if row is None else booking_from_row(row)


def _record_member(connection: sqlite3.Connection, actor: Actor, now: str) -> None:
    if isinstance(actor, SmokePrincipal):
        return
    connection.execute(
        "INSERT INTO members (id, email, display_name, last_seen) VALUES (?, ?, ?, ?) "
        "ON CONFLICT (id) DO UPDATE SET email = excluded.email, "
        "display_name = excluded.display_name, last_seen = excluded.last_seen",
        (actor.id, actor.email, actor.name, now),
    )


class Bookings:
    def __init__(self, database: Path, layout: Layout) -> None:
        self._database = database
        self._layout = layout
        self._desk_ids = frozenset(desk.id for area in layout.areas for desk in area.desks)
        self._room_ids = frozenset(room.id for room in layout.meeting_rooms.rooms)
        self._smoke_desk_id = layout.smoke_test_desk.id
        migrate(database)

    def state_for_date(self, actor: Actor, date: dt.date, clock: Clock) -> State | Refusal:
        if isinstance(actor, SmokePrincipal):
            return Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        held = self._held_desks(date)
        with closing(connect(self._database)) as connection:
            held_slots = held_rooms(connection, date)
            scopes = blocked_scopes(connection, date)
        everything = OFFICE_SCOPE in scopes
        desks = tuple(
            self._desk_state(
                desk.id,
                area.id,
                desk.label,
                actor.id,
                held,
                blocked=everything or desk.id in scopes,
            )
            for area in self._layout.areas
            for desk in area.desks
        )
        rooms = tuple(
            room_state(room, actor.id, date, held_slots, blocked=everything or room.id in scopes)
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
            return self._desk_conflict(connection, _owner_id(actor), desk_id, date)

    def book_desk(
        self, actor: Actor, desk_id: str, date: dt.date, clock: Clock
    ) -> DeskBooking | Refusal:
        refusal = self._refusal_before_reading_bookings(actor, desk_id, date, clock)
        if refusal is not None:
            return refusal
        owner_id = _owner_id(actor)
        now = clock().astimezone(dt.UTC).isoformat()
        with self._write_transaction() as connection:
            conflict = self._desk_conflict(connection, owner_id, desk_id, date)
            if conflict is not None:
                return conflict
            _record_member(connection, actor, now)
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

    def check_room_booking(
        self, actor: Actor, room_id: str, date: dt.date, slots: SlotRange, clock: Clock
    ) -> Refusal | None:
        refusal = self._room_refusal_before_reading_bookings(
            actor, room_id, date, slots, clock=clock
        )
        if refusal is not None:
            return refusal
        starts_at, ends_at = slots.instants(date)
        with closing(connect(self._database)) as connection:
            return self._room_conflict(
                connection, _owner_id(actor), room_id, date, (starts_at, ends_at)
            )

    def book_room(
        self, actor: Actor, room_id: str, date: dt.date, slots: SlotRange, clock: Clock
    ) -> RoomBooking | Refusal:
        refusal = self._room_refusal_before_reading_bookings(
            actor, room_id, date, slots, clock=clock
        )
        if refusal is not None:
            return refusal
        owner_id = _owner_id(actor)
        starts_at, ends_at = slots.instants(date)
        now = clock().astimezone(dt.UTC).isoformat()
        with self._write_transaction() as connection:
            conflict = self._room_conflict(
                connection, owner_id, room_id, date, (starts_at, ends_at)
            )
            if conflict is not None:
                return conflict
            _record_member(connection, actor, now)
            cursor = connection.execute(
                "INSERT INTO bookings (kind, space_id, owner_id, local_date, starts_at, "
                "ends_at, status, created_at) VALUES ('room', ?, ?, ?, ?, ?, 'active', ?)",
                (
                    room_id,
                    owner_id,
                    date.isoformat(),
                    starts_at.isoformat(),
                    ends_at.isoformat(),
                    now,
                ),
            )
            identifier = cursor.lastrowid
        if identifier is None:
            raise RuntimeError("SQLite didn't report the new Booking's id.")
        return RoomBooking(
            id=identifier,
            owner_id=owner_id,
            room_id=room_id,
            date=date,
            starts_at=starts_at,
            ends_at=ends_at,
            status=BookingStatus.ACTIVE,
        )

    def check_cancellation(self, actor: Actor, booking_id: int, clock: Clock) -> Booking | Refusal:
        local_today(clock)
        with closing(connect(self._database)) as connection:
            return self._cancellable(actor, _find_booking(connection, booking_id), clock)

    def cancel(self, actor: Actor, booking_id: int, clock: Clock) -> Booking | Refusal:
        local_today(clock)
        now = clock().astimezone(dt.UTC).isoformat()
        with self._write_transaction() as connection:
            allowed = self._cancellable(actor, _find_booking(connection, booking_id), clock)
            if isinstance(allowed, Refusal):
                return allowed
            connection.execute(
                "UPDATE bookings SET status = 'cancelled', cancelled_by = ?, cancelled_at = ? "
                "WHERE id = ? AND status = 'active'",
                (_canceller(actor, allowed).value, now, booking_id),
            )
        return replace(
            allowed, status=BookingStatus.CANCELLED, cancelled_by=_canceller(actor, allowed)
        )

    def preview_block(
        self, actor: Actor, scope: str, from_date: dt.date, to_date: dt.date, clock: Clock
    ) -> BlockPreview | Refusal:
        refusal = self._block_refusal(actor, scope, from_date, to_date, clock)
        if refusal is not None:
            return refusal
        with closing(connect(self._database)) as connection:
            affected = overlapping(
                connection,
                scope,
                from_date,
                to_date,
                smoke_desk_id=self._smoke_desk_id,
                clock=clock,
            )
        return BlockPreview(scope, from_date, to_date, affected)

    def create_block(
        self, actor: Actor, scope: str, from_date: dt.date, to_date: dt.date, clock: Clock
    ) -> Block | Refusal:
        refusal = self._block_refusal(actor, scope, from_date, to_date, clock)
        if refusal is not None:
            return refusal
        now = clock().astimezone(dt.UTC).isoformat()
        with self._write_transaction() as connection:
            _record_member(connection, actor, now)
            block = insert_block(
                connection, scope, from_date, to_date, created_by=_owner_id(actor), now=now
            )
            affected = overlapping(
                connection,
                scope,
                from_date,
                to_date,
                smoke_desk_id=self._smoke_desk_id,
                clock=clock,
            )
            cancel_by_admin(connection, affected, now)
        return block

    def lift_block(self, actor: Actor, block_id: int, clock: Clock) -> Block | Refusal:
        refusal = self._block_admin_refusal(actor)
        if refusal is not None:
            return refusal
        local_today(clock)
        now = clock().astimezone(dt.UTC).isoformat()
        with self._write_transaction() as connection:
            block = find_block(connection, block_id)
            if block is None:
                return Refusal(Reason.UNKNOWN_BLOCK)
            if block.lifted:
                return Refusal(Reason.ALREADY_LIFTED)
            mark_lifted(connection, block_id, now)
        return replace(block, lifted=True)

    def active_blocks(self, actor: Actor, clock: Clock) -> tuple[Block, ...] | Refusal:
        refusal = self._block_admin_refusal(actor)
        if refusal is not None:
            return refusal
        today = local_today(clock)
        with closing(connect(self._database)) as connection:
            return active_blocks(connection, today)

    def holds_on(self, actor: Actor, date: dt.date, clock: Clock) -> DayHolds | Refusal:
        if isinstance(actor, SmokePrincipal):
            return Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        if not isinstance(actor, Admin):
            return Refusal(Reason.NOT_ADMIN)
        local_today(clock)
        with closing(connect(self._database)) as connection:
            held = held_on(connection, date, clock)
        return day_holds(self._layout, date, held)

    def list_bookings(self, actor: Actor, clock: Clock) -> tuple[Booking, ...] | Refusal:
        if isinstance(actor, SmokePrincipal):
            return Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        local_today(clock)
        with closing(connect(self._database)) as connection:
            rows = connection.execute(
                "SELECT id, kind, owner_id, space_id, local_date, starts_at, ends_at, status, "
                "cancelled_by FROM bookings WHERE owner_id = ?",
                (actor.id,),
            ).fetchall()
        everything = [booking_from_row(row) for row in rows]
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
        self, actor: Actor, booking: Booking | None, clock: Clock
    ) -> Booking | Refusal:
        if booking is None:
            return Refusal(Reason.UNKNOWN_BOOKING)
        if isinstance(actor, SmokePrincipal) and not (
            isinstance(booking, DeskBooking) and booking.desk_id == self._smoke_desk_id
        ):
            return Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        if not _may_cancel(actor, booking):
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

    def _room_refusal_before_reading_bookings(
        self, actor: Actor, room_id: str, date: dt.date, slots: SlotRange, *, clock: Clock
    ) -> Refusal | None:
        if isinstance(actor, SmokePrincipal):
            return Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        if room_id not in self._room_ids:
            return Refusal(Reason.UNKNOWN_SPACE)
        if not slots.is_valid:
            return Refusal(Reason.INVALID_SLOTS)
        return _room_time_refusal(date, slots, clock)

    @staticmethod
    def _block_admin_refusal(actor: Actor) -> Refusal | None:
        if isinstance(actor, SmokePrincipal):
            return Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        if not isinstance(actor, Admin):
            return Refusal(Reason.NOT_ADMIN)
        return None

    def _block_refusal(
        self, actor: Actor, scope: str, from_date: dt.date, to_date: dt.date, clock: Clock
    ) -> Refusal | None:
        refusal = self._block_admin_refusal(actor)
        if refusal is not None:
            return refusal
        if scope != OFFICE_SCOPE and scope not in self._desk_ids | self._room_ids:
            return Refusal(Reason.UNKNOWN_SPACE)
        if to_date < from_date:
            return Refusal(Reason.INVALID_RANGE)
        if from_date < local_today(clock):
            return Refusal(Reason.BLOCK_STARTS_IN_THE_PAST)
        return None

    def _desk_conflict(
        self, connection: sqlite3.Connection, owner_id: str, desk_id: str, date: dt.date
    ) -> Refusal | None:
        if space_is_blocked(connection, desk_id, date, self._smoke_desk_id):
            return Refusal(Reason.BLOCKED)
        return _conflict(connection, owner_id, desk_id, date)

    def _room_conflict(
        self,
        connection: sqlite3.Connection,
        owner_id: str,
        room_id: str,
        date: dt.date,
        instants: tuple[dt.datetime, dt.datetime],
    ) -> Refusal | None:
        if space_is_blocked(connection, room_id, date, self._smoke_desk_id):
            return Refusal(Reason.BLOCKED)
        return room_conflict(connection, owner_id, room_id, *instants)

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
        desk_id: str,
        area_id: str,
        label: str,
        viewer_id: str,
        held: dict[str, tuple[str, str]],
        *,
        blocked: bool,
    ) -> DeskState:
        if blocked:
            return DeskState(desk_id, area_id, label, SpaceState.BLOCKED, None)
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


def _room_time_refusal(date: dt.date, slots: SlotRange, clock: Clock) -> Refusal | None:
    if not in_booking_window(date, clock):
        return Refusal(Reason.OUTSIDE_WINDOW)
    if not is_work_day(date):
        return Refusal(Reason.NOT_WORK_DAY)
    if slots.count > MAX_SLOTS_PER_BOOKING:
        return Refusal(Reason.TOO_LONG)
    if clock() >= slots.first_slot_ends_at(date):
        return Refusal(Reason.SLOT_ENDED)
    return None


def _conflict(
    connection: sqlite3.Connection, owner_id: str, desk_id: str, date: dt.date
) -> Refusal | None:
    own = connection.execute(
        "SELECT id, kind, owner_id, space_id, local_date, starts_at, ends_at, status, "
        "cancelled_by FROM bookings "
        "WHERE kind = 'desk' AND status = 'active' AND owner_id = ? AND local_date = ?",
        (owner_id, date.isoformat()),
    ).fetchone()
    if own is not None:
        return Refusal(Reason.ALREADY_BOOKED_THAT_DAY, booking_from_row(own))
    taken = connection.execute(
        "SELECT 1 FROM bookings "
        "WHERE kind = 'desk' AND status = 'active' AND space_id = ? AND local_date = ?",
        (desk_id, date.isoformat()),
    ).fetchone()
    if taken is not None:
        return Refusal(Reason.DESK_TAKEN)
    return None
