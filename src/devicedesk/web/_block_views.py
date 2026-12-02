import datetime as dt
from dataclasses import dataclass

from devicedesk.booking import (
    OFFICE_SCOPE,
    AffectedBooking,
    Block,
    BlockPreview,
    Reason,
    Refusal,
)
from devicedesk.layout import Layout
from devicedesk.web._admin_views import ADMIN_ADDRESS
from devicedesk.web._views import (
    REFUSAL_STATUS,
    RefusalView,
    date_label,
    desk_where,
    find_desk,
    find_room,
    room_where,
)

BLOCKS_ADDRESS = "/admin/blocks"
NEW_BLOCK_ADDRESS = "/admin/blocks/new"
WHOLE_OFFICE = "The whole Office"
BACK_TO_ADMIN = "Back to the admin page"


@dataclass(frozen=True, slots=True)
class ScopeOption:
    value: str
    label: str


@dataclass(frozen=True, slots=True)
class ScopeGroup:
    name: str
    options: tuple[ScopeOption, ...]


@dataclass(frozen=True, slots=True)
class BlockView:
    id: int
    scope: str
    scope_kind: str
    scope_text: str
    from_date: str
    to_date: str
    range_text: str
    lift_address: str
    lift_label: str


@dataclass(frozen=True, slots=True)
class AffectedView:
    booking_id: int
    where: str
    owner_name: str
    owner_email: str
    when: str


@dataclass(frozen=True, slots=True)
class PreviewView:
    scope: str
    scope_kind: str
    scope_text: str
    from_date: str
    to_date: str
    range_text: str
    affected: tuple[AffectedView, ...]
    count_text: str


def scope_kind(layout: Layout, scope: str) -> str:
    if scope == OFFICE_SCOPE:
        return "office"
    return "desk" if find_desk(layout, scope) is not None else "room"


def scope_text(layout: Layout, scope: str) -> str:
    if scope == OFFICE_SCOPE:
        return WHOLE_OFFICE
    return (
        desk_where(layout, scope)
        if scope_kind(layout, scope) == "desk"
        else room_where(layout, scope)
    )


def range_text(from_date: dt.date, to_date: dt.date) -> str:
    if from_date == to_date:
        return date_label(from_date)
    return f"{date_label(from_date)} to {date_label(to_date)}"


def scope_groups(layout: Layout) -> tuple[ScopeGroup, ...]:
    areas = tuple(
        ScopeGroup(
            area.name,
            tuple(ScopeOption(desk.id, f"{area.name}, {desk.label}") for desk in area.desks),
        )
        for area in layout.areas
    )
    rooms = ScopeGroup(
        layout.meeting_rooms.name,
        tuple(ScopeOption(room.id, room.label) for room in layout.meeting_rooms.rooms),
    )
    return (ScopeGroup("Everything", (ScopeOption(OFFICE_SCOPE, WHOLE_OFFICE),)), *areas, rooms)


def block_view(layout: Layout, block: Block) -> BlockView:
    where = scope_text(layout, block.scope)
    when = range_text(block.from_date, block.to_date)
    return BlockView(
        id=block.id,
        scope=block.scope,
        scope_kind=scope_kind(layout, block.scope),
        scope_text=where,
        from_date=block.from_date.isoformat(),
        to_date=block.to_date.isoformat(),
        range_text=when,
        lift_address=f"{BLOCKS_ADDRESS}/{block.id}/lift",
        lift_label=f"Lift the Block on {where}, {when}",
    )


def _affected_where(layout: Layout, space_id: str) -> str:
    return (
        desk_where(layout, space_id)
        if find_room(layout, space_id) is None
        else room_where(layout, space_id)
    )


def _affected_view(layout: Layout, booking: AffectedBooking) -> AffectedView:
    return AffectedView(
        booking_id=booking.booking_id,
        where=_affected_where(layout, booking.space_id),
        owner_name=booking.owner_name or "Unknown member",
        owner_email=booking.owner_email,
        when=f"{date_label(booking.date)}, {booking.times}",
    )


def _count_text(count: int) -> str:
    if count == 0:
        return "No Bookings are affected."
    noun = "Booking" if count == 1 else "Bookings"
    return f"{count} {noun} will be cancelled and marked cancelled by admin."


def preview_view(layout: Layout, preview: BlockPreview) -> PreviewView:
    return PreviewView(
        scope=preview.scope,
        scope_kind=scope_kind(layout, preview.scope),
        scope_text=scope_text(layout, preview.scope),
        from_date=preview.from_date.isoformat(),
        to_date=preview.to_date.isoformat(),
        range_text=range_text(preview.from_date, preview.to_date),
        affected=tuple(_affected_view(layout, booking) for booking in preview.affected),
        count_text=_count_text(len(preview.affected)),
    )


BLOCK_MESSAGES = {
    Reason.NOT_ADMIN: "Only Admins can Block Spaces. Nothing was blocked.",
    Reason.SMOKE_PRINCIPAL_OUT_OF_SCOPE: "That identity can't manage Blocks. Nothing was blocked.",
    Reason.UNKNOWN_SPACE: "There's no such Space to Block. Pick a Desk, the Meeting Room or the "
    "whole Office. Nothing was blocked.",
    Reason.INVALID_RANGE: "A Block can't end before it starts. Pick an end date on or after "
    "the start date. Nothing was blocked.",
    Reason.BLOCK_STARTS_IN_THE_PAST: "A Block can't start in the past. Pick today or a later "
    "start date. Nothing was blocked.",
    Reason.UNKNOWN_BLOCK: "That Block doesn't exist. Nothing was lifted.",
    Reason.ALREADY_LIFTED: "That Block was already lifted. Nothing more to do.",
}


def block_refusal_view(refusal: Refusal) -> RefusalView:
    return RefusalView(
        refusal.reason.value,
        BLOCK_MESSAGES.get(refusal.reason, "That Block can't be made. Nothing was blocked."),
        ADMIN_ADDRESS,
        BACK_TO_ADMIN,
        REFUSAL_STATUS[refusal.reason],
    )
