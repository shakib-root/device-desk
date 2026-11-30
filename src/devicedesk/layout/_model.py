from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Desk:
    id: str
    label: str


@dataclass(frozen=True, slots=True)
class Area:
    id: str
    name: str
    desks: tuple[Desk, ...]


@dataclass(frozen=True, slots=True)
class MeetingRoom:
    id: str
    label: str
    capacity: int


@dataclass(frozen=True, slots=True)
class MeetingRooms:
    name: str
    rooms: tuple[MeetingRoom, ...]


@dataclass(frozen=True, slots=True)
class Layout:
    areas: tuple[Area, ...]
    meeting_rooms: MeetingRooms
    smoke_test_desk: Desk

    @property
    def visible_space_ids(self) -> tuple[str, ...]:
        desk_ids = tuple(desk.id for area in self.areas for desk in area.desks)
        room_ids = tuple(room.id for room in self.meeting_rooms.rooms)
        return desk_ids + room_ids
