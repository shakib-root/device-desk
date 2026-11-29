import datetime as dt
from zoneinfo import ZoneInfo

DHAKA = ZoneInfo("Asia/Dhaka")
END_OF_DAY_HOUR = 22


def now() -> dt.datetime:
    return dt.datetime.now(tz=DHAKA)


def stamp(moment: dt.datetime) -> str:
    return moment.astimezone(DHAKA).strftime("%Y-%m-%d %H:%M")


def build_day_due(moment: dt.datetime, last_wrapped: dt.date) -> dt.date | None:
    local = moment.astimezone(DHAKA)
    latest_ended = local.date()
    if local.hour < END_OF_DAY_HOUR:
        latest_ended -= dt.timedelta(days=1)
    return latest_ended if latest_ended > last_wrapped else None
