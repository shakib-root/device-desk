import datetime as dt

from devicedesk.booking._records import Booking, BookingStatus, Canceller, DeskBooking, RoomBooking

type BookingRow = tuple[int, str, str, str, str, str | None, str | None, str, str | None]


def booking_from_row(row: BookingRow) -> Booking:
    identifier, kind, owner_id, space_id, local_date, starts_at, ends_at, status, cancelled_by = row
    cancelled = None if cancelled_by is None else Canceller(cancelled_by)
    if kind == "room":
        if starts_at is None or ends_at is None:
            raise ValueError(f"Room Booking {identifier} has no times. Check the bookings table.")
        return RoomBooking(
            id=identifier,
            owner_id=owner_id,
            room_id=space_id,
            date=dt.date.fromisoformat(local_date),
            starts_at=dt.datetime.fromisoformat(starts_at),
            ends_at=dt.datetime.fromisoformat(ends_at),
            status=BookingStatus(status),
            cancelled_by=cancelled,
        )
    return DeskBooking(
        id=identifier,
        owner_id=owner_id,
        desk_id=space_id,
        date=dt.date.fromisoformat(local_date),
        status=BookingStatus(status),
        cancelled_by=cancelled,
    )
