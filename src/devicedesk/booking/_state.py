import datetime as dt
from dataclasses import dataclass
from enum import StrEnum

from devicedesk.booking._records import Booking


class SpaceState(StrEnum):
    FREE = "free"
    MINE = "mine"
    TAKEN = "taken"
    PARTLY_BOOKED = "partly_booked"
    BLOCKED = "blocked"


class Reason(StrEnum):
    SMOKE_PRINCIPAL_OUT_OF_SCOPE = "smoke_principal_out_of_scope"
    UNKNOWN_SPACE = "unknown_space"
    OUTSIDE_WINDOW = "outside_window"
    NOT_WORK_DAY = "not_work_day"
    DESK_TAKEN = "desk_taken"
    ALREADY_BOOKED_THAT_DAY = "already_booked_that_day"
    UNKNOWN_BOOKING = "unknown_booking"
    NOT_OWNER = "not_owner"
    ALREADY_CANCELLED = "already_cancelled"
    BOOKING_ENDED = "booking_ended"
    TOO_LONG = "too_long"
    OVERLAP = "overlap"
    SLOT_ENDED = "slot_ended"
    INVALID_SLOTS = "invalid_slots"
    NOT_ADMIN = "not_admin"
    BLOCKED = "blocked"
    INVALID_RANGE = "invalid_range"
    BLOCK_STARTS_IN_THE_PAST = "block_starts_in_the_past"
    UNKNOWN_BLOCK = "unknown_block"
    ALREADY_LIFTED = "already_lifted"


@dataclass(frozen=True, slots=True)
class Refusal:
    reason: Reason
    existing: Booking | None = None


def initials_of(name: str) -> str:
    words = name.split()
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[-1][0]).upper()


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
    owner: Owner | None = None

    def to_json(self) -> dict[str, object]:
        owner = (
            None
            if self.owner is None
            else {"initials": self.owner.initials, "name": self.owner.name}
        )
        return {
            "start": self.start.strftime("%H:%M"),
            "end": self.end.strftime("%H:%M"),
            "state": self.state.value,
            "owner": owner,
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
