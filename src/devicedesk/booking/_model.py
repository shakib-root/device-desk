from dataclasses import dataclass
from datetime import date, time
from enum import StrEnum


class SpaceState(StrEnum):
    FREE = "free"
    MINE = "mine"
    TAKEN = "taken"
    PARTLY_BOOKED = "partly_booked"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class Owner:
    initials: str
    name: str


@dataclass(frozen=True)
class SlotView:
    start: time
    end: time
    state: SpaceState


@dataclass(frozen=True)
class DeskView:
    id: str
    area_id: str
    label: str
    state: SpaceState
    owner: Owner | None


@dataclass(frozen=True)
class RoomView:
    id: str
    label: str
    capacity: int
    state: SpaceState
    slots: tuple[SlotView, ...]


SpaceView = DeskView | RoomView


@dataclass(frozen=True)
class DayState:
    date: date
    readonly: bool
    spaces: tuple[SpaceView, ...]
