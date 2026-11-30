from dataclasses import dataclass
from datetime import date, time

from devicedesk.booking import DayState, DeskView, RoomView, SpaceState, SpaceView
from devicedesk.layout import Layout

STATE_WORDS = {
    SpaceState.FREE: "free",
    SpaceState.MINE: "mine",
    SpaceState.TAKEN: "taken",
    SpaceState.PARTLY_BOOKED: "partly booked",
    SpaceState.BLOCKED: "blocked",
}


@dataclass(frozen=True)
class SpaceRow:
    id: str
    kind: str
    label: str
    accessible_name: str
    state: str
    state_word: str
    initials: str
    owner_name: str


@dataclass(frozen=True)
class SlotRow:
    start: str
    end: str
    state: str
    state_word: str


@dataclass(frozen=True)
class OverviewCard:
    title: str
    href: str
    free: int
    total: int


def format_time(value: time) -> str:
    return f"{value:%H:%M}"


def format_day(value: date) -> str:
    return f"{value:%a} {value.day} {value:%b}"


def state_to_json(state: DayState) -> dict[str, object]:
    return {
        "date": state.date.isoformat(),
        "readonly": state.readonly,
        "spaces": [_space_to_json(space) for space in state.spaces],
    }


def _space_to_json(space: SpaceView) -> dict[str, object]:
    if isinstance(space, DeskView):
        return {
            "id": space.id,
            "kind": "desk",
            "area": space.area_id,
            "label": space.label,
            "state": space.state.value,
            "owner": (
                {"initials": space.owner.initials, "name": space.owner.name}
                if space.owner
                else None
            ),
        }
    return {
        "id": space.id,
        "kind": "room",
        "label": space.label,
        "capacity": space.capacity,
        "state": space.state.value,
        "slots": [
            {
                "start": format_time(slot.start),
                "end": format_time(slot.end),
                "state": slot.state.value,
            }
            for slot in space.slots
        ],
    }


def desk_rows(state: DayState, layout: Layout, area_id: str) -> list[SpaceRow]:
    area = layout.area(area_id)
    area_name = area.name if area else area_id
    return [
        _desk_row(space, area_name)
        for space in state.spaces
        if isinstance(space, DeskView) and space.area_id == area_id
    ]


def room_row(room: RoomView) -> SpaceRow:
    word = STATE_WORDS[room.state]
    return SpaceRow(
        id=room.id,
        kind="room",
        label=room.label,
        accessible_name=f"{room.label}, {word}",
        state=room.state.value,
        state_word=word,
        initials="",
        owner_name="",
    )


def slot_rows(room: RoomView) -> list[SlotRow]:
    return [
        SlotRow(
            start=format_time(slot.start),
            end=format_time(slot.end),
            state=slot.state.value,
            state_word=STATE_WORDS[slot.state],
        )
        for slot in room.slots
    ]


def overview_cards(state: DayState, layout: Layout) -> list[OverviewCard]:
    cards: list[OverviewCard] = []
    for area in layout.areas:
        desks = [
            space
            for space in state.spaces
            if isinstance(space, DeskView) and space.area_id == area.id
        ]
        cards.append(
            OverviewCard(
                title=area.name,
                href=f"/areas/{area.id}",
                free=sum(desk.state is SpaceState.FREE for desk in desks),
                total=len(desks),
            )
        )
    rooms = [space for space in state.spaces if isinstance(space, RoomView)]
    for room in layout.meeting_rooms:
        cards.append(
            OverviewCard(
                title=room.name,
                href="/meeting-room",
                free=sum(view.state is SpaceState.FREE for view in rooms if view.id == room.id),
                total=1,
            )
        )
    return cards


def _desk_row(desk: DeskView, area_name: str) -> SpaceRow:
    word = STATE_WORDS[desk.state]
    owner_name = desk.owner.name if desk.owner else ""
    suffix = f" by {owner_name}" if owner_name and desk.state is SpaceState.TAKEN else ""
    return SpaceRow(
        id=desk.id,
        kind="desk",
        label=desk.label,
        accessible_name=f"{area_name}, {desk.label}, {word}{suffix}",
        state=desk.state.value,
        state_word=word,
        initials=desk.owner.initials if desk.owner else "",
        owner_name=owner_name,
    )
