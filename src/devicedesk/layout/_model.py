from dataclasses import dataclass


class LayoutError(Exception):
    pass


@dataclass(frozen=True)
class Desk:
    id: str
    label: str
    area_id: str | None
    hidden: bool


@dataclass(frozen=True)
class MeetingRoom:
    id: str
    name: str
    capacity: int


@dataclass(frozen=True)
class Area:
    id: str
    name: str
    desks: tuple[Desk, ...]


@dataclass(frozen=True)
class Layout:
    areas: tuple[Area, ...]
    meeting_rooms: tuple[MeetingRoom, ...]
    smoke_test_desk: Desk

    def area(self, area_id: str) -> Area | None:
        return next((area for area in self.areas if area.id == area_id), None)

    def desks_in(self, area_id: str) -> tuple[Desk, ...]:
        area = self.area(area_id)
        return area.desks if area else ()

    def visible_desks(self) -> tuple[Desk, ...]:
        return tuple(desk for area in self.areas for desk in area.desks)

    def meeting_room(self, room_id: str) -> MeetingRoom | None:
        return next((room for room in self.meeting_rooms if room.id == room_id), None)
