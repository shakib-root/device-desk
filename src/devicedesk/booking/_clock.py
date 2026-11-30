import datetime as dt
from collections.abc import Callable
from zoneinfo import ZoneInfo

DHAKA = ZoneInfo("Asia/Dhaka")

type Clock = Callable[[], dt.datetime]


def system_clock() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def local_today(clock: Clock) -> dt.date:
    now = clock()
    if now.tzinfo is None:
        raise ValueError("The clock returned a time without a time zone. Return an aware datetime.")
    return now.astimezone(DHAKA).date()
