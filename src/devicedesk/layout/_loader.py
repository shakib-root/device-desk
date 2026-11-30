import re
from importlib import resources
from pathlib import Path
from typing import cast

import yaml

from devicedesk.layout._model import Area, Desk, Layout, MeetingRoom, MeetingRooms

SOURCE = "layout.yaml"
URL_SAFE_ID = re.compile(r"[a-z0-9][a-z0-9-]*")


class LayoutError(ValueError):
    pass


def load_layout(path: Path | None = None) -> Layout:
    if path is not None:
        return parse_layout(path.read_text(encoding="utf-8"))
    bundled = resources.files("devicedesk.layout").joinpath(SOURCE)
    return parse_layout(bundled.read_text(encoding="utf-8"))


def parse_layout(text: str) -> Layout:
    try:
        data: object = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise LayoutError(f"{SOURCE} is not valid YAML ({error}). Fix the syntax.") from error
    top = _mapping(data, "the top level", {"areas", "meeting_rooms", "smoke_test_desk"})
    areas = tuple(
        _area(item, index) for index, item in enumerate(_sequence(top, "areas", "the top level"))
    )
    meeting_rooms = _meeting_rooms(top.get("meeting_rooms"))
    smoke_test_desk = _desk(top.get("smoke_test_desk"), "smoke_test_desk")
    layout = Layout(areas=areas, meeting_rooms=meeting_rooms, smoke_test_desk=smoke_test_desk)
    _check_unique_ids(layout)
    return layout


def _area(value: object, index: int) -> Area:
    where = f"areas[{index}]"
    fields = _mapping(value, where, {"id", "name", "desks"})
    area_id = _text(fields, "id", where)
    if not URL_SAFE_ID.fullmatch(area_id):
        raise LayoutError(
            f"{SOURCE}: area id '{area_id}' is not usable in a URL. "
            "Use lowercase letters, digits and hyphens."
        )
    desks = tuple(
        _desk(item, f"area '{area_id}' desk {number}")
        for number, item in enumerate(_sequence(fields, "desks", f"area '{area_id}'"), start=1)
    )
    if not desks:
        raise LayoutError(f"{SOURCE}: area '{area_id}' has no desks. Add at least one desk.")
    return Area(id=area_id, name=_text(fields, "name", where), desks=desks)


def _desk(value: object, where: str) -> Desk:
    fields = _mapping(value, where, {"id", "label"})
    return Desk(id=_text(fields, "id", where), label=_text(fields, "label", where))


def _meeting_rooms(value: object) -> MeetingRooms:
    fields = _mapping(value, "meeting_rooms", {"name", "rooms"})
    rooms = tuple(
        _room(item, index) for index, item in enumerate(_sequence(fields, "rooms", "meeting_rooms"))
    )
    return MeetingRooms(name=_text(fields, "name", "meeting_rooms"), rooms=rooms)


def _room(value: object, index: int) -> MeetingRoom:
    where = f"meeting_rooms.rooms[{index}]"
    fields = _mapping(value, where, {"id", "label", "capacity"})
    capacity = fields.get("capacity")
    if not isinstance(capacity, int) or isinstance(capacity, bool) or capacity < 1:
        raise LayoutError(
            f"{SOURCE}: {where} needs a capacity that is a whole number of 1 or more."
        )
    return MeetingRoom(
        id=_text(fields, "id", where), label=_text(fields, "label", where), capacity=capacity
    )


def _check_unique_ids(layout: Layout) -> None:
    seen: set[str] = set()
    every_id = (*layout.visible_space_ids, layout.smoke_test_desk.id)
    for space_id in every_id:
        if space_id in seen:
            raise LayoutError(
                f"{SOURCE}: space id '{space_id}' is used twice. Give every space its own id."
            )
        seen.add(space_id)
    area_ids = [area.id for area in layout.areas]
    for area_id in area_ids:
        if area_ids.count(area_id) > 1:
            raise LayoutError(
                f"{SOURCE}: area id '{area_id}' is used twice. Give every area its own id."
            )


def _mapping(value: object, where: str, allowed: set[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise LayoutError(f"{SOURCE}: {where} must be a mapping. Fix its shape.")
    fields = cast(dict[object, object], value)
    unknown = sorted(str(key) for key in fields if key not in allowed)
    if unknown:
        raise LayoutError(
            f"{SOURCE}: unknown key '{unknown[0]}' in {where}. "
            f"Allowed keys: {', '.join(sorted(allowed))}."
        )
    missing = sorted(key for key in allowed if key not in fields)
    if missing:
        raise LayoutError(f"{SOURCE}: {where} is missing '{missing[0]}'. Add it.")
    return {str(key): item for key, item in fields.items()}


def _sequence(fields: dict[str, object], key: str, where: str) -> list[object]:
    value = fields.get(key)
    if not isinstance(value, list):
        raise LayoutError(f"{SOURCE}: '{key}' in {where} must be a list. Fix its shape.")
    return cast(list[object], value)


def _text(fields: dict[str, object], key: str, where: str) -> str:
    value = fields.get(key)
    if not isinstance(value, str) or not value.strip():
        raise LayoutError(f"{SOURCE}: '{key}' in {where} must be non-empty text. Fix it.")
    return value
