import datetime as dt
from dataclasses import dataclass

from devicedesk.booking import (
    BOOKING_WINDOW_DAYS,
    BookingStatus,
    Canceller,
    Clock,
    DeskBooking,
    DeskState,
    Reason,
    Refusal,
    RoomState,
    SlotState,
    SpaceState,
    State,
)
from devicedesk.layout import Area, Desk, Layout

EN_DASH = chr(0x2013)

STATE_TEXT = {
    SpaceState.FREE: "free",
    SpaceState.MINE: "mine",
    SpaceState.TAKEN: "taken",
    SpaceState.PARTLY_BOOKED: "partly booked",
    SpaceState.BLOCKED: "blocked",
}
VISIBLE_STATE_TEXT = {**STATE_TEXT, SpaceState.MINE: "You"}
REFUSAL_STATUS = {
    Reason.DESK_TAKEN: 409,
    Reason.ALREADY_BOOKED_THAT_DAY: 409,
    Reason.OUTSIDE_WINDOW: 422,
    Reason.NOT_WORK_DAY: 422,
    Reason.UNKNOWN_SPACE: 404,
    Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE: 403,
    Reason.UNKNOWN_BOOKING: 404,
    Reason.NOT_OWNER: 403,
    Reason.ALREADY_CANCELLED: 409,
    Reason.BOOKING_ENDED: 409,
}
MY_BOOKINGS_ADDRESS = "/my-bookings"
CANCELLED_TEXT = {Canceller.OWNER: "Cancelled by you", Canceller.ADMIN: "Cancelled by admin"}


@dataclass(frozen=True, slots=True)
class SlotView:
    times: str
    state_text: str


@dataclass(frozen=True, slots=True)
class SpaceView:
    kind: str
    id: str
    label: str
    accessible_name: str
    state: str
    state_text: str
    visible_state_text: str
    capacity: int | None
    slots: tuple[SlotView, ...]
    owner_initials: str | None = None
    owner_name: str | None = None
    book_address: str | None = None


@dataclass(frozen=True, slots=True)
class CardView:
    name: str
    address: str
    free_text: str


@dataclass(frozen=True, slots=True)
class RefusalView:
    reason: str
    message: str
    link_address: str
    link_text: str
    status: int


@dataclass(frozen=True, slots=True)
class BookingView:
    id: int
    where: str
    when: str
    date: str
    status: str
    status_text: str
    cancel_address: str | None


def date_label(date: dt.date) -> str:
    return f"{date:%a} {date.day} {date:%b}"


def desk_where(layout: Layout, desk_id: str) -> str:
    found = find_desk(layout, desk_id)
    return desk_id if found is None else f"{found[0].name}, {found[1].label}"


def booking_status(booking: DeskBooking, clock: Clock) -> str:
    if booking.status is BookingStatus.CANCELLED:
        return "cancelled"
    return "past" if booking.has_ended(clock) else "upcoming"


def booking_view(layout: Layout, booking: DeskBooking, clock: Clock) -> BookingView:
    status = booking_status(booking, clock)
    if status == "cancelled":
        status_text = CANCELLED_TEXT[booking.cancelled_by or Canceller.OWNER]
    else:
        status_text = status.capitalize()
    return BookingView(
        id=booking.id,
        where=desk_where(layout, booking.desk_id),
        when=f"{date_label(booking.date)}, all day",
        date=booking.date.isoformat(),
        status=status,
        status_text=status_text,
        cancel_address=cancel_address(booking.id) if status == "upcoming" else None,
    )


def cancel_address(booking_id: int) -> str:
    return f"/bookings/{booking_id}/cancel"


def cancel_refusal_view(refusal: Refusal) -> RefusalView:
    status = REFUSAL_STATUS[refusal.reason]
    messages = {
        Reason.NOT_OWNER: "That Booking belongs to someone else, so only they can cancel it. "
        "Nothing was cancelled.",
        Reason.ALREADY_CANCELLED: "That Booking is already cancelled. Nothing more to do.",
        Reason.BOOKING_ENDED: "That Booking has already ended, so it can't be cancelled any "
        "more. It stays in your history.",
        Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE: "That Booking can't be cancelled from here.",
    }
    return RefusalView(
        refusal.reason.value,
        messages.get(refusal.reason, "That Booking can't be cancelled."),
        MY_BOOKINGS_ADDRESS,
        "Back to My bookings",
        status,
    )


def area_address(area: Area, date: dt.date | None) -> str:
    return f"/areas/{area.id}" if date is None else f"/areas/{area.id}?date={date.isoformat()}"


def find_desk(layout: Layout, desk_id: str) -> tuple[Area, Desk] | None:
    return next(
        ((area, desk) for area in layout.areas for desk in area.desks if desk.id == desk_id), None
    )


def desk_view(desk: DeskState, area_name: str, book_address: str | None) -> SpaceView:
    state_text = STATE_TEXT[desk.state]
    accessible_state = state_text if desk.owner is None else f"{state_text} by {desk.owner.name}"
    return SpaceView(
        kind="desk",
        id=desk.id,
        label=desk.label,
        accessible_name=f"{area_name}, {desk.label}, {accessible_state}",
        state=desk.state.value,
        state_text=state_text,
        visible_state_text=VISIBLE_STATE_TEXT[desk.state],
        capacity=None,
        slots=(),
        owner_initials=None if desk.owner is None else desk.owner.initials,
        owner_name=None if desk.owner is None else desk.owner.name,
        book_address=book_address if desk.state is SpaceState.FREE else None,
    )


def room_view(room: RoomState) -> SpaceView:
    state_text = STATE_TEXT[room.state]
    return SpaceView(
        kind="room",
        id=room.id,
        label=room.label,
        accessible_name=f"{room.label}, capacity {room.capacity}, {state_text}",
        state=room.state.value,
        state_text=state_text,
        visible_state_text=VISIBLE_STATE_TEXT[room.state],
        capacity=room.capacity,
        slots=tuple(_slot_view(slot) for slot in room.slots),
    )


def _slot_view(slot: SlotState) -> SlotView:
    return SlotView(
        times=f"{slot.start:%H:%M}{EN_DASH}{slot.end:%H:%M}", state_text=STATE_TEXT[slot.state]
    )


def area_views(
    layout: Layout, state: State, area_id: str, can_book: bool
) -> list[SpaceView] | None:
    area = next((candidate for candidate in layout.areas if candidate.id == area_id), None)
    if area is None:
        return None
    return [
        desk_view(
            space,
            area.name,
            f"/desks/{space.id}/book?date={state.date.isoformat()}" if can_book else None,
        )
        for space in state.spaces
        if isinstance(space, DeskState) and space.area == area.id
    ]


def meeting_room_views(state: State) -> list[SpaceView]:
    return [room_view(space) for space in state.spaces if isinstance(space, RoomState)]


def overview_cards(layout: Layout, state: State, date: dt.date) -> list[CardView]:
    query = f"?date={date.isoformat()}"
    cards: list[CardView] = []
    for area in layout.areas:
        desks = [
            space
            for space in state.spaces
            if isinstance(space, DeskState) and space.area == area.id
        ]
        free = sum(1 for desk in desks if desk.state is SpaceState.FREE)
        cards.append(
            CardView(
                name=area.name,
                address=f"/areas/{area.id}{query}",
                free_text=f"{free} of {len(desks)} free",
            )
        )
    rooms = [space for space in state.spaces if isinstance(space, RoomState)]
    free_rooms = sum(1 for room in rooms if room.state is SpaceState.FREE)
    cards.append(
        CardView(
            name=layout.meeting_rooms.name,
            address=f"/meeting-rooms{query}",
            free_text=f"{free_rooms} of {len(rooms)} free",
        )
    )
    return cards


def refusal_view(
    layout: Layout, refusal: Refusal, area: Area, desk: Desk, date: dt.date
) -> RefusalView:
    status = REFUSAL_STATUS[refusal.reason]
    where = f"{area.name}, {desk.label}"
    if refusal.reason is Reason.DESK_TAKEN:
        return RefusalView(
            refusal.reason.value,
            f"{where} was taken a moment ago, so nothing was booked. Pick another free Desk.",
            area_address(area, date),
            f"Back to {area.name}",
            status,
        )
    if refusal.reason is Reason.ALREADY_BOOKED_THAT_DAY and refusal.existing is not None:
        held = find_desk(layout, refusal.existing.desk_id)
        held_area, held_desk = held if held is not None else (area, desk)
        return RefusalView(
            refusal.reason.value,
            f"You already have {held_area.name}, {held_desk.label} on {date_label(date)}, "
            "and a Member can hold one Desk a day. Nothing was booked.",
            area_address(held_area, date),
            "See your Booking",
            status,
        )
    if refusal.reason is Reason.OUTSIDE_WINDOW:
        return RefusalView(
            refusal.reason.value,
            f"{date_label(date)} is outside the booking window. You can book from today to "
            f"{BOOKING_WINDOW_DAYS} days ahead.",
            area_address(area, None),
            f"Back to {area.name} today",
            status,
        )
    if refusal.reason is Reason.NOT_WORK_DAY:
        return RefusalView(
            refusal.reason.value,
            f"{date_label(date)} isn't a Work Day. Desks can't be booked on Fridays or "
            "Saturdays: pick a day from Sunday to Thursday.",
            area_address(area, None),
            f"Back to {area.name} today",
            status,
        )
    return RefusalView(
        refusal.reason.value,
        f"{where} can't be booked.",
        area_address(area, date),
        f"Back to {area.name}",
        status,
    )
