import datetime as dt
from dataclasses import dataclass
from enum import StrEnum


class SpaceState(StrEnum):
    FREE = "free"
    MINE = "mine"
    TAKEN = "taken"
    PARTLY_BOOKED = "partly_booked"
    BLOCKED = "blocked"


class Reason(StrEnum):
    SMOKE_PRINCIPAL_OUT_OF_SCOPE = "smoke_principal_out_of_scope"


@dataclass(frozen=True, slots=True)
class Refusal:
    reason: Reason


@dataclass(frozen=True, slots=True)
class Owner:
    initials: str
    name: str


@dataclass(frozen=True, slots=True)
class DeskState:
    id: str
    area: str
    label: str
    state: SpaceState
    owner: Owner | None

    def to_json(self) -> dict[str, object]:
        owner = (
            None
            if self.owner is None
            else {"initials": self.owner.initials, "name": self.owner.name}
        )
        return {
            "id": self.id,
            "kind": "desk",
            "area": self.area,
            "label": self.label,
            "state": self.state.value,
            "owner": owner,
        }


@dataclass(frozen=True, slots=True)
class SlotState:
    start: dt.time
    end: dt.time
    state: SpaceState

    def to_json(self) -> dict[str, object]:
        return {
            "start": self.start.strftime("%H:%M"),
            "end": self.end.strftime("%H:%M"),
            "state": self.state.value,
        }


@dataclass(frozen=True, slots=True)
class RoomState:
    id: str
    label: str
    capacity: int
    state: SpaceState
    slots: tuple[SlotState, ...]

    def to_json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "kind": "room",
            "label": self.label,
            "capacity": self.capacity,
            "state": self.state.value,
            "slots": [slot.to_json() for slot in self.slots],
        }


@dataclass(frozen=True, slots=True)
class State:
    date: dt.date
    readonly: bool
    spaces: tuple[DeskState | RoomState, ...]

    def to_json(self) -> dict[str, object]:
        return {
            "date": self.date.isoformat(),
            "readonly": self.readonly,
            "spaces": [space.to_json() for space in self.spaces],
        }
