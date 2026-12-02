import datetime as dt
import sqlite3
from dataclasses import dataclass

from devicedesk.booking._clock import DHAKA, Clock
from devicedesk.booking._records import Booking, DeskBooking
from devicedesk.booking._rows import booking_from_row
from devicedesk.layout import Layout

EN_DASH = chr(0x2013)
ALL_DAY = "all day"


@dataclass(frozen=True, slots=True)
class Hold:
    booking_id: int
    owner_name: str
    owner_email: str
    times: str
    cancellable: bool


@dataclass(frozen=True, slots=True)
class SpaceHolds:
    id: str
    kind: str
    area: str | None
    label: str
    holds: tuple[Hold, ...]


@dataclass(frozen=True, slots=True)
class DayHolds:
    date: dt.date
    spaces: tuple[SpaceHolds, ...]


def times_of(booking: Booking) -> str:
    if isinstance(booking, DeskBooking):
        return ALL_DAY
    start = booking.starts_at.astimezone(DHAKA).time()
    end = booking.ends_at.astimezone(DHAKA).time()
    return f"{start:%H:%M}{EN_DASH}{end:%H:%M}"


def space_id_of(booking: Booking) -> str:
    return booking.desk_id if isinstance(booking, DeskBooking) else booking.room_id


def _begins(booking: Booking) -> tuple[dt.datetime, int]:
    return booking.begins_at, booking.id


def held_on(
    connection: sqlite3.Connection, date: dt.date, clock: Clock
) -> dict[str, tuple[Hold, ...]]:
    rows = connection.execute(
        "SELECT b.id, b.kind, b.owner_id, b.space_id, b.local_date, b.starts_at, b.ends_at, "
        "b.status, b.cancelled_by, COALESCE(m.display_name, ''), COALESCE(m.email, '') "
        "FROM bookings b LEFT JOIN members m ON m.id = b.owner_id "
        "WHERE b.status = 'active' AND b.local_date = ?",
        (date.isoformat(),),
    ).fetchall()
    found = sorted(
        ((booking_from_row(row[:9]), str(row[9]), str(row[10])) for row in rows),
        key=lambda entry: _begins(entry[0]),
    )
    grouped: dict[str, list[Hold]] = {}
    for booking, name, email in found:
        grouped.setdefault(space_id_of(booking), []).append(
            Hold(booking.id, name, email, times_of(booking), not booking.has_ended(clock))
        )
    return {space_id: tuple(holds) for space_id, holds in grouped.items()}


def day_holds(layout: Layout, date: dt.date, held: dict[str, tuple[Hold, ...]]) -> DayHolds:
    desks = tuple(
        SpaceHolds(desk.id, "desk", area.id, desk.label, held.get(desk.id, ()))
        for area in layout.areas
        for desk in area.desks
    )
    rooms = tuple(
        SpaceHolds(room.id, "room", None, room.label, held.get(room.id, ()))
        for room in layout.meeting_rooms.rooms
    )
    return DayHolds(date=date, spaces=(*desks, *rooms))
