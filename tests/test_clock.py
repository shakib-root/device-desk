import datetime as dt

from devdriver import clock


def at(day: int, hour: int) -> dt.datetime:
    return dt.datetime(2026, 12, day, hour, 0, tzinfo=clock.DHAKA)


def test_day_is_due_after_22_dhaka() -> None:
    assert clock.build_day_due(at(1, 22), dt.date(2026, 11, 30)) == dt.date(2026, 12, 1)


def test_day_is_not_due_before_22() -> None:
    assert clock.build_day_due(at(1, 21), dt.date(2026, 11, 30)) is None


def test_missed_evening_is_wrapped_after_midnight() -> None:
    assert clock.build_day_due(at(2, 3), dt.date(2026, 11, 30)) == dt.date(2026, 12, 1)


def test_wrapped_day_is_not_repeated() -> None:
    assert clock.build_day_due(at(1, 23), dt.date(2026, 12, 1)) is None


def test_utc_input_is_converted_to_dhaka() -> None:
    utc_evening = dt.datetime(2026, 12, 1, 16, 30, tzinfo=dt.UTC)
    assert clock.build_day_due(utc_evening, dt.date(2026, 11, 30)) == dt.date(2026, 12, 1)
