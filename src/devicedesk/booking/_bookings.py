from datetime import date
from pathlib import Path
from typing import Self

from sqlalchemy import Engine

from devicedesk.booking._calendar import in_booking_window, office_today, slot_boundaries
from devicedesk.booking._clock import Clock
from devicedesk.booking._database import open_engine
from devicedesk.booking._model import DayState, DeskView, RoomView, SlotView, SpaceState
from devicedesk.identity import Actor
from devicedesk.layout import Layout


class Bookings:
    def __init__(self, engine: Engine, layout: Layout) -> None:
        self._engine = engine
        self._layout = layout

    @classmethod
    def open(cls, database_path: Path, layout: Layout) -> Self:
        return cls(open_engine(database_path), layout)

    def close(self) -> None:
        self._engine.dispose()

    def state_for_date(self, actor: Actor, on_date: date, clock: Clock) -> DayState:
        readonly = not in_booking_window(office_today(clock), on_date)
        desks = tuple(
            DeskView(
                id=desk.id,
                area_id=area.id,
                label=desk.label,
                state=SpaceState.FREE,
                owner=None,
            )
            for area in self._layout.areas
            for desk in area.desks
        )
        rooms = tuple(
            RoomView(
                id=room.id,
                label=room.name,
                capacity=room.capacity,
                state=SpaceState.FREE,
                slots=tuple(
                    SlotView(start=start, end=end, state=SpaceState.FREE)
                    for start, end in slot_boundaries()
                ),
            )
            for room in self._layout.meeting_rooms
        )
        return DayState(date=on_date, readonly=readonly, spaces=desks + rooms)
