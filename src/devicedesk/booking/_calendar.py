from datetime import date, time, timedelta
from zoneinfo import ZoneInfo

from devicedesk.booking._clock import Clock

OFFICE_TIMEZONE = ZoneInfo("Asia/Dhaka")
BOOKING_WINDOW_DAYS = 14
SLOT_MINUTES = 30
DAY_START = time(9, 0)
DAY_END = time(18, 0)


def office_today(clock: Clock) -> date:
    return clock.now().astimezone(OFFICE_TIMEZONE).date()


def in_booking_window(today: date, target: date) -> bool:
    return today <= target <= today + timedelta(days=BOOKING_WINDOW_DAYS)


def slot_boundaries() -> list[tuple[time, time]]:
    first = DAY_START.hour * 60 + DAY_START.minute
    last = DAY_END.hour * 60 + DAY_END.minute
    return [
        (_clock_time(minute), _clock_time(minute + SLOT_MINUTES))
        for minute in range(first, last, SLOT_MINUTES)
    ]


def _clock_time(minutes_since_midnight: int) -> time:
    return time(minutes_since_midnight // 60, minutes_since_midnight % 60)
