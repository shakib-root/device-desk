import datetime as dt
import sqlite3
from dataclasses import dataclass

from devicedesk.booking._records import RoomBooking
from devicedesk.booking._rows import booking_from_row
from devicedesk.booking._slots import SLOT_TIMES, slot_instants
from devicedesk.booking._state import (
    Owner,
    Reason,
    Refusal,
    RoomState,
    SlotState,
    SpaceState,
    initials_of,
)
from devicedesk.layout import MeetingRoom


@dataclass(frozen=True, slots=True)
class HeldRoom:
    room_id: str
    owner_id: str
    owner_name: str
    starts_at: dt.datetime
    ends_at: dt.datetime


def held_rooms(connection: sqlite3.Connection, date: dt.date) -> tuple[HeldRoom, ...]:
    rows = connection.execute(
        "SELECT b.space_id, b.owner_id, COALESCE(m.display_name, ''), b.starts_at, b.ends_at "
        "FROM bookings b LEFT JOIN members m ON m.id = b.owner_id "
        "WHERE b.kind = 'room' AND b.status = 'active' AND b.local_date = ?",
        (date.isoformat(),),
    ).fetchall()
    return tuple(
        HeldRoom(
            str(room_id),
            str(owner),
            str(name),
            dt.datetime.fromisoformat(str(starts_at)),
            dt.datetime.fromisoformat(str(ends_at)),
        )
        for room_id, owner, name, starts_at, ends_at in rows
    )


def _slot_state(
    room_id: str, viewer_id: str, date: dt.date, number: int, held: tuple[HeldRoom, ...]
) -> SlotState:
    start, end = SLOT_TIMES[number]
    begins, finishes = slot_instants(date, number, number)
    holder = next(
        (
            each
            for each in held
            if each.room_id == room_id and each.starts_at <= begins and finishes <= each.ends_at
        ),
        None,
    )
    if holder is None:
        return SlotState(start, end, SpaceState.FREE)
    if holder.owner_id == viewer_id:
        return SlotState(start, end, SpaceState.MINE)
    owner = Owner(initials=initials_of(holder.owner_name), name=holder.owner_name)
    return SlotState(start, end, SpaceState.TAKEN, owner)


def _room_summary(slots: tuple[SlotState, ...]) -> SpaceState:
    states = {slot.state for slot in slots}
    if SpaceState.MINE in states:
        return SpaceState.MINE
    if states == {SpaceState.TAKEN}:
        return SpaceState.TAKEN
    if SpaceState.TAKEN in states:
        return SpaceState.PARTLY_BOOKED
    return SpaceState.FREE


def room_state(
    room: MeetingRoom,
    viewer_id: str,
    date: dt.date,
    held: tuple[HeldRoom, ...],
    *,
    blocked: bool,
) -> RoomState:
    if blocked:
        return RoomState(
            id=room.id,
            label=room.label,
            capacity=room.capacity,
            state=SpaceState.BLOCKED,
            slots=tuple(SlotState(start, end, SpaceState.BLOCKED) for start, end in SLOT_TIMES),
        )
    slots = tuple(
        _slot_state(room.id, viewer_id, date, number, held) for number in range(len(SLOT_TIMES))
    )
    return RoomState(
        id=room.id,
        label=room.label,
        capacity=room.capacity,
        state=_room_summary(slots),
        slots=slots,
    )


def room_conflict(
    connection: sqlite3.Connection,
    owner_id: str,
    room_id: str,
    starts_at: dt.datetime,
    ends_at: dt.datetime,
) -> Refusal | None:
    row = connection.execute(
        "SELECT id, kind, owner_id, space_id, local_date, starts_at, ends_at, status, "
        "cancelled_by FROM bookings "
        "WHERE kind = 'room' AND status = 'active' AND starts_at < ? AND ends_at > ? "
        "AND (space_id = ? OR owner_id = ?) ORDER BY owner_id = ? DESC, id LIMIT 1",
        (ends_at.isoformat(), starts_at.isoformat(), room_id, owner_id, owner_id),
    ).fetchone()
    if row is None:
        return None
    clashing = booking_from_row(row)
    if isinstance(clashing, RoomBooking) and clashing.owner_id == owner_id:
        return Refusal(Reason.OVERLAP, clashing)
    return Refusal(Reason.OVERLAP)
