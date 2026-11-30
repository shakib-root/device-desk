import datetime as dt
from collections.abc import Callable
from zoneinfo import ZoneInfo

DHAKA = ZoneInfo("Asia/Dhaka")
BOOKING_WINDOW_DAYS = 14

type Clock = Callable[[], dt.datetime]


def system_clock() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def local_today(clock: Clock) -> dt.date:
    now = clock()
    if now.tzinfo is None:
        raise ValueError("The clock returned a time without a time zone. Return an aware datetime.")
    return now.astimezone(DHAKA).date()


def booking_window(clock: Clock) -> tuple[dt.date, dt.date]:
    today = local_today(clock)
    return today, today + dt.timedelta(days=BOOKING_WINDOW_DAYS)


def in_booking_window(date: dt.date, clock: Clock) -> bool:
    first, last = booking_window(clock)
    return first <= date <= last
