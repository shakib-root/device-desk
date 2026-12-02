import datetime as dt

from devicedesk.booking import (
    BOOKING_WINDOW_DAYS,
    DHAKA,
    MAX_SLOTS_PER_BOOKING,
    Reason,
    Refusal,
    RoomBooking,
    SlotRange,
    slot_ending_at,
    slot_starting_at,
)
from devicedesk.layout import MeetingRoom
from devicedesk.web._views import (
    MEETING_ROOMS_ADDRESS,
    MY_BOOKINGS_ADDRESS,
    REFUSAL_STATUS,
    RefusalView,
    date_label,
    room_when,
)

MINUTES_PER_SLOT = 30
MAX_HOURS = MAX_SLOTS_PER_BOOKING * MINUTES_PER_SLOT // 60


def parse_slots(start: str, end: str) -> SlotRange | None:
    try:
        first = slot_starting_at(dt.time.fromisoformat(start))
        last = slot_ending_at(dt.time.fromisoformat(end))
    except ValueError:
        return None
    if first is None or last is None:
        return None
    return SlotRange(first, last)


def parse_times(start: str, end: str) -> tuple[dt.time, dt.time] | None:
    try:
        return dt.time.fromisoformat(start), dt.time.fromisoformat(end)
    except ValueError:
        return None


def timeline_address(date: dt.date | None) -> str:
    return MEETING_ROOMS_ADDRESS if date is None else f"{MEETING_ROOMS_ADDRESS}?date={date}"


def when_text(date: dt.date, start: str, end: str) -> str:
    times = parse_times(start, end)
    return date_label(date) if times is None else room_when(date, *times)


def _own_overlap_text(room: MeetingRoom, existing: RoomBooking) -> str:
    start = existing.starts_at.astimezone(DHAKA)
    end = existing.ends_at.astimezone(DHAKA)
    held = room_when(existing.date, start.time(), end.time())
    return (
        f"You already hold {room.label} on {held}, and your Room Bookings can't overlap. "
        "Nothing was booked."
    )


def room_refusal_view(refusal: Refusal, room: MeetingRoom, date: dt.date) -> RefusalView:
    status = REFUSAL_STATUS[refusal.reason]
    reason = refusal.reason.value
    back = timeline_address(date)
    if refusal.reason is Reason.OVERLAP and isinstance(refusal.existing, RoomBooking):
        return RefusalView(
            reason,
            _own_overlap_text(room, refusal.existing),
            MY_BOOKINGS_ADDRESS,
            "See your Booking",
            status,
        )
    messages = {
        Reason.OVERLAP: f"{room.label} is already held for part of that time, so nothing was "
        "booked. Pick a gap on the timeline.",
        Reason.TOO_LONG: f"A Room Booking can be at most {MAX_HOURS} hours "
        f"({MAX_SLOTS_PER_BOOKING} Slots), so nothing was booked. Pick a shorter time.",
        Reason.SLOT_ENDED: "That Slot has already ended today, so nothing was booked. Pick a Slot "
        "that hasn't ended: the one in progress can still be booked.",
        Reason.BLOCKED: f"{room.label} is blocked on {date_label(date)}, so nothing was booked. "
        "Pick another day.",
        Reason.INVALID_SLOTS: "Pick a start and an end on the half hour between 09:00 and 18:00, "
        "with the end after the start. Nothing was booked.",
        Reason.OUTSIDE_WINDOW: f"{date_label(date)} is outside the booking window. You can book "
        f"from today to {BOOKING_WINDOW_DAYS} days ahead.",
        Reason.NOT_WORK_DAY: f"{date_label(date)} isn't a Work Day. {room.label} can't be booked "
        "on Fridays or Saturdays: pick a day from Sunday to Thursday.",
    }
    if refusal.reason in {Reason.OUTSIDE_WINDOW, Reason.NOT_WORK_DAY}:
        return RefusalView(
            reason,
            messages[refusal.reason],
            timeline_address(None),
            f"Back to {room.label} today",
            status,
        )
    return RefusalView(
        reason,
        messages.get(refusal.reason, f"{room.label} can't be booked."),
        back,
        f"Back to the {room.label} timeline",
        status,
    )
