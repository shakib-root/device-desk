from dataclasses import dataclass

from devicedesk.booking import DayHolds, Hold, SpaceHolds
from devicedesk.layout import Layout
from devicedesk.web._views import cancel_address

ADMIN_ADDRESS = "/admin"


@dataclass(frozen=True, slots=True)
class HoldView:
    booking_id: int
    owner_name: str
    owner_email: str
    times: str
    cancel_address: str | None
    cancel_label: str


@dataclass(frozen=True, slots=True)
class AdminSpaceView:
    id: str
    label: str
    accessible_name: str
    holds: tuple[HoldView, ...]


@dataclass(frozen=True, slots=True)
class AdminSectionView:
    name: str
    spaces: tuple[AdminSpaceView, ...]


def admin_address(date: str | None) -> str:
    return ADMIN_ADDRESS if date is None else f"{ADMIN_ADDRESS}?date={date}"


def _hold_view(space_name: str, hold: Hold) -> HoldView:
    return HoldView(
        booking_id=hold.booking_id,
        owner_name=hold.owner_name or "Unknown member",
        owner_email=hold.owner_email,
        times=hold.times,
        cancel_address=cancel_address(hold.booking_id) if hold.cancellable else None,
        cancel_label=f"Cancel {hold.owner_name or 'Unknown member'}'s Booking of {space_name}, "
        f"{hold.times}",
    )


def _accessible_name(place: str, holds: tuple[HoldView, ...]) -> str:
    if not holds:
        return f"{place}, free"
    held = "; ".join(f"{hold.owner_name}, {hold.times}" for hold in holds)
    return f"{place}, held by {held}"


def _space_view(place: str, space: SpaceHolds) -> AdminSpaceView:
    name = f"{place}, {space.label}" if space.kind == "desk" else space.label
    holds = tuple(_hold_view(name, hold) for hold in space.holds)
    return AdminSpaceView(space.id, space.label, _accessible_name(name, holds), holds)


def admin_sections(layout: Layout, day: DayHolds) -> list[AdminSectionView]:
    sections = [
        AdminSectionView(
            area.name,
            tuple(_space_view(area.name, space) for space in day.spaces if space.area == area.id),
        )
        for area in layout.areas
    ]
    rooms = tuple(
        _space_view(layout.meeting_rooms.name, space)
        for space in day.spaces
        if space.kind == "room"
    )
    return [*sections, AdminSectionView(layout.meeting_rooms.name, rooms)]
