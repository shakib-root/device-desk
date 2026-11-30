import datetime as dt
import sqlite3
from pathlib import Path

from devicedesk.booking._clock import Clock, local_today
from devicedesk.booking._state import (
    DeskState,
    Reason,
    Refusal,
    RoomState,
    SlotState,
    SpaceState,
    State,
)
from devicedesk.identity import Actor, SmokePrincipal
from devicedesk.layout import Layout

BOOKING_WINDOW_DAYS = 14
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


class Bookings:
    def __init__(self, database: Path, layout: Layout) -> None:
        self._database = database
        self._layout = layout
        connection = sqlite3.connect(database)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
        finally:
            connection.close()

    def state_for_date(self, actor: Actor, date: dt.date, clock: Clock) -> State | Refusal:
        if isinstance(actor, SmokePrincipal):
            return Refusal(Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE)
        today = local_today(clock)
        inside_window = today <= date <= today + dt.timedelta(days=BOOKING_WINDOW_DAYS)
        desks = tuple(
            DeskState(id=desk.id, area=area.id, label=desk.label, state=SpaceState.FREE, owner=None)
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
        return State(date=date, readonly=not inside_window, spaces=(*desks, *rooms))
