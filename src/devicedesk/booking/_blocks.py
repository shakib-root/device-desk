import datetime as dt
import sqlite3
from dataclasses import dataclass

from devicedesk.booking._clock import Clock
from devicedesk.booking._holds import space_id_of, times_of
from devicedesk.booking._rows import booking_from_row

OFFICE_SCOPE = "office"


@dataclass(frozen=True, slots=True)
class Block:
    id: int
    scope: str
    from_date: dt.date
    to_date: dt.date
    created_by: str
    lifted: bool = False

    @property
    def is_office(self) -> bool:
        return self.scope == OFFICE_SCOPE


@dataclass(frozen=True, slots=True)
class AffectedBooking:
    booking_id: int
    space_id: str
    owner_name: str
    owner_email: str
    date: dt.date
    times: str


@dataclass(frozen=True, slots=True)
class BlockPreview:
    scope: str
    from_date: dt.date
    to_date: dt.date
    affected: tuple[AffectedBooking, ...]


type BlockRow = tuple[int, str, str, str, str, str | None]


def block_from_row(row: BlockRow) -> Block:
    identifier, scope, from_date, to_date, created_by, lifted_at = row
    return Block(
        id=identifier,
        scope=scope,
        from_date=dt.date.fromisoformat(from_date),
        to_date=dt.date.fromisoformat(to_date),
        created_by=created_by,
        lifted=lifted_at is not None,
    )


def find_block(connection: sqlite3.Connection, block_id: int) -> Block | None:
    row = connection.execute(
        "SELECT id, scope, from_date, to_date, created_by, lifted_at FROM blocks WHERE id = ?",
        (block_id,),
    ).fetchone()
    return None if row is None else block_from_row(row)


def active_blocks(connection: sqlite3.Connection, today: dt.date) -> tuple[Block, ...]:
    rows = connection.execute(
        "SELECT id, scope, from_date, to_date, created_by, lifted_at FROM blocks "
        "WHERE lifted_at IS NULL AND to_date >= ? ORDER BY from_date, id",
        (today.isoformat(),),
    ).fetchall()
    return tuple(block_from_row(row) for row in rows)


def blocked_scopes(connection: sqlite3.Connection, date: dt.date) -> frozenset[str]:
    rows = connection.execute(
        "SELECT DISTINCT scope FROM blocks "
        "WHERE lifted_at IS NULL AND from_date <= ? AND to_date >= ?",
        (date.isoformat(), date.isoformat()),
    ).fetchall()
    return frozenset(str(scope) for (scope,) in rows)


def space_is_blocked(
    connection: sqlite3.Connection, space_id: str, date: dt.date, smoke_desk_id: str
) -> bool:
    if space_id == smoke_desk_id:
        return False
    scopes = blocked_scopes(connection, date)
    return space_id in scopes or OFFICE_SCOPE in scopes


def insert_block(
    connection: sqlite3.Connection,
    scope: str,
    from_date: dt.date,
    to_date: dt.date,
    *,
    created_by: str,
    now: str,
) -> Block:
    cursor = connection.execute(
        "INSERT INTO blocks (scope, from_date, to_date, created_by, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (scope, from_date.isoformat(), to_date.isoformat(), created_by, now),
    )
    identifier = cursor.lastrowid
    if identifier is None:
        raise RuntimeError("SQLite didn't report the new Block's id.")
    return Block(identifier, scope, from_date, to_date, created_by)


def mark_lifted(connection: sqlite3.Connection, block_id: int, now: str) -> None:
    connection.execute(
        "UPDATE blocks SET lifted_at = ? WHERE id = ? AND lifted_at IS NULL", (now, block_id)
    )


def overlapping(
    connection: sqlite3.Connection,
    scope: str,
    from_date: dt.date,
    to_date: dt.date,
    *,
    smoke_desk_id: str,
    clock: Clock,
) -> tuple[AffectedBooking, ...]:
    rows = connection.execute(
        "SELECT b.id, b.kind, b.owner_id, b.space_id, b.local_date, b.starts_at, b.ends_at, "
        "b.status, b.cancelled_by, COALESCE(m.display_name, ''), COALESCE(m.email, '') "
        "FROM bookings b LEFT JOIN members m ON m.id = b.owner_id "
        "WHERE b.status = 'active' AND b.local_date BETWEEN ? AND ? AND b.space_id != ? "
        "AND (? OR b.space_id = ?)",
        (
            from_date.isoformat(),
            to_date.isoformat(),
            smoke_desk_id,
            scope == OFFICE_SCOPE,
            scope,
        ),
    ).fetchall()
    found = sorted(
        ((booking_from_row(row[:9]), str(row[9]), str(row[10])) for row in rows),
        key=lambda entry: (entry[0].begins_at, entry[0].id),
    )
    return tuple(
        AffectedBooking(
            booking_id=booking.id,
            space_id=space_id_of(booking),
            owner_name=name,
            owner_email=email,
            date=booking.date,
            times=times_of(booking),
        )
        for booking, name, email in found
        if not booking.has_ended(clock)
    )


def cancel_by_admin(
    connection: sqlite3.Connection, affected: tuple[AffectedBooking, ...], now: str
) -> None:
    connection.executemany(
        "UPDATE bookings SET status = 'cancelled', cancelled_by = 'admin', cancelled_at = ? "
        "WHERE id = ? AND status = 'active'",
        [(now, booking.booking_id) for booking in affected],
    )
