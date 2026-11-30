import datetime as dt
from dataclasses import dataclass

from devicedesk.booking import DeskState, RoomState, SlotState, SpaceState, State
from devicedesk.layout import Layout

EN_DASH = chr(0x2013)

STATE_TEXT = {
    SpaceState.FREE: "free",
    SpaceState.MINE: "mine",
    SpaceState.TAKEN: "taken",
    SpaceState.PARTLY_BOOKED: "partly booked",
    SpaceState.BLOCKED: "blocked",
}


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
    capacity: int | None
    slots: tuple[SlotView, ...]


@dataclass(frozen=True, slots=True)
class CardView:
    name: str
    address: str
    free_text: str


def date_label(date: dt.date) -> str:
    return f"{date:%a} {date.day} {date:%b}"


def desk_view(desk: DeskState, area_name: str) -> SpaceView:
    state_text = STATE_TEXT[desk.state]
    return SpaceView(
        kind="desk",
        id=desk.id,
        label=desk.label,
        accessible_name=f"{area_name}, {desk.label}, {state_text}",
        state=desk.state.value,
        state_text=state_text,
        capacity=None,
        slots=(),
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
        capacity=room.capacity,
        slots=tuple(_slot_view(slot) for slot in room.slots),
    )


def _slot_view(slot: SlotState) -> SlotView:
    return SlotView(
        times=f"{slot.start:%H:%M}{EN_DASH}{slot.end:%H:%M}", state_text=STATE_TEXT[slot.state]
    )


def area_views(layout: Layout, state: State, area_id: str) -> list[SpaceView] | None:
    area = next((candidate for candidate in layout.areas if candidate.id == area_id), None)
    if area is None:
        return None
    return [
        desk_view(space, area.name)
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
