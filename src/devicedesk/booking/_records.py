import datetime as dt
from dataclasses import dataclass
from enum import StrEnum

from devicedesk.booking._clock import DHAKA, Clock, local_today

SMOKE_PRINCIPAL_ID = "smoke-principal"
ONE_DAY = dt.timedelta(days=1)


class BookingStatus(StrEnum):
    ACTIVE = "active"
    CANCELLED = "cancelled"


class Canceller(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"


def end_of_local_day(date: dt.date) -> dt.datetime:
    return dt.datetime.combine(date + ONE_DAY, dt.time.min, tzinfo=DHAKA)


@dataclass(frozen=True, slots=True)
class DeskBooking:
    id: int
    owner_id: str
    desk_id: str
    date: dt.date
    status: BookingStatus
    cancelled_by: Canceller | None = None

    @property
    def begins_at(self) -> dt.datetime:
        return dt.datetime.combine(self.date, dt.time.min, tzinfo=DHAKA)

    def has_ended(self, clock: Clock) -> bool:
        local_today(clock)
        return clock() >= end_of_local_day(self.date)

    def is_upcoming(self, clock: Clock) -> bool:
        return self.status is BookingStatus.ACTIVE and not self.has_ended(clock)


@dataclass(frozen=True, slots=True)
class RoomBooking:
    id: int
    owner_id: str
    room_id: str
    date: dt.date
    starts_at: dt.datetime
    ends_at: dt.datetime
    status: BookingStatus
    cancelled_by: Canceller | None = None

    @property
    def begins_at(self) -> dt.datetime:
        return self.starts_at

    def has_started(self, clock: Clock) -> bool:
        local_today(clock)
        return clock() >= self.starts_at

    def has_ended(self, clock: Clock) -> bool:
        local_today(clock)
        return clock() >= self.ends_at

    def is_upcoming(self, clock: Clock) -> bool:
        return self.status is BookingStatus.ACTIVE and not self.has_ended(clock)


type Booking = DeskBooking | RoomBooking
