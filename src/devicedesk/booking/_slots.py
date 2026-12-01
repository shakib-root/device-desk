import datetime as dt
from dataclasses import dataclass

from devicedesk.booking._clock import DHAKA

FIRST_SLOT_START = dt.time(9, 0)
LAST_SLOT_END = dt.time(18, 0)
SLOT_LENGTH = dt.timedelta(minutes=30)
MAX_SLOTS_PER_BOOKING = 4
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
SLOT_COUNT = len(SLOT_TIMES)


@dataclass(frozen=True, slots=True)
class SlotRange:
    first: int
    last: int

    @property
    def count(self) -> int:
        return self.last - self.first + 1

    @property
    def is_valid(self) -> bool:
        return 0 <= self.first <= self.last < SLOT_COUNT

    def instants(self, date: dt.date) -> tuple[dt.datetime, dt.datetime]:
        return slot_instants(date, self.first, self.last)

    def first_slot_ends_at(self, date: dt.date) -> dt.datetime:
        return slot_instants(date, self.first, self.first)[1]


def slot_starting_at(time: dt.time) -> int | None:
    return next((number for number, (start, _) in enumerate(SLOT_TIMES) if start == time), None)


def slot_ending_at(time: dt.time) -> int | None:
    return next((number for number, (_, end) in enumerate(SLOT_TIMES) if end == time), None)


def slot_instants(date: dt.date, first: int, last: int) -> tuple[dt.datetime, dt.datetime]:
    start = dt.datetime.combine(date, SLOT_TIMES[first][0], tzinfo=DHAKA)
    end = dt.datetime.combine(date, SLOT_TIMES[last][1], tzinfo=DHAKA)
    return start.astimezone(dt.UTC), end.astimezone(dt.UTC)
