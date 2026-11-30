import datetime as dt
from dataclasses import dataclass
from enum import StrEnum

SMOKE_PRINCIPAL_ID = "smoke-principal"


class BookingStatus(StrEnum):
    ACTIVE = "active"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class DeskBooking:
    id: int
    owner_id: str
    desk_id: str
    date: dt.date
    status: BookingStatus
