import re
from pathlib import Path
from typing import cast

import yaml

from devicedesk.layout._model import Area, Desk, Layout, LayoutError, MeetingRoom

PACKAGED_LAYOUT = Path(__file__).with_name("layout.yaml")
ID_PATTERN = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
TOP_LEVEL_KEYS = {"areas", "meeting_rooms", "smoke_test_desk"}


def load_layout(path: Path | None = None) -> Layout:
    source = path or PACKAGED_LAYOUT
    return parse_layout(source.read_text(encoding="utf-8"))


def parse_layout(text: str) -> Layout:
    try:
        data: object = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise LayoutError(f"Layout is not valid YAML: {error}") from error
    root = _mapping(data, "the layout", TOP_LEVEL_KEYS)
    areas = tuple(
        _area(item, f"areas[{index}]")
        for index, item in enumerate(_sequence(root.get("areas"), "areas"))
    )
    rooms = tuple(
        _meeting_room(item, f"meeting_rooms[{index}]")
        for index, item in enumerate(_sequence(root.get("meeting_rooms"), "meeting_rooms"))
    )
    smoke = _desk(root.get("smoke_test_desk"), "smoke_test_desk", area_id=None, hidden=True)
    _require_unique_ids(areas, rooms, smoke)
    return Layout(areas=areas, meeting_rooms=rooms, smoke_test_desk=smoke)


def _mapping(value: object, where: str, allowed: set[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise LayoutError(f"{where} must be a mapping. Write it as key: value pairs.")
    found = {str(key): item for key, item in cast(dict[object, object], value).items()}
    unknown = sorted(set(found) - allowed)
    if unknown:
        raise LayoutError(
            f"{where} has unknown key {unknown[0]!r}. Allowed keys: {', '.join(sorted(allowed))}."
        )
    missing = sorted(allowed - set(found))
    if missing:
        raise LayoutError(f"{where} is missing {missing[0]!r}. Add it.")
    return found


def _sequence(value: object, where: str) -> list[object]:
    if not isinstance(value, list) or not value:
        raise LayoutError(f"{where} must be a list with at least one entry. Add an entry.")
    return list(cast(list[object], value))


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LayoutError(f"{where} must be a non-empty text value.")
    return value.strip()


def _identifier(value: object, where: str) -> str:
    text = _text(value, where)
    if not ID_PATTERN.fullmatch(text):
        raise LayoutError(
            f"{where} {text!r} is not a valid id. Use lowercase letters, digits and single "
            "hyphens, such as a1-d3."
        )
    return text


def _area(item: object, where: str) -> Area:
    fields = _mapping(item, where, {"id", "name", "desks"})
    area_id = _identifier(fields["id"], f"{where}.id")
    desks = tuple(
        _desk(desk, f"{where}.desks[{index}]", area_id=area_id, hidden=False)
        for index, desk in enumerate(_sequence(fields["desks"], f"{where}.desks (area {area_id})"))
    )
    labels = [desk.label for desk in desks]
    for label in labels:
        if labels.count(label) > 1:
            raise LayoutError(
                f"Area {area_id} has two desks labelled {label!r}. Give each desk its own label."
            )
    return Area(id=area_id, name=_text(fields["name"], f"{where}.name"), desks=desks)


def _desk(item: object, where: str, area_id: str | None, hidden: bool) -> Desk:
    fields = _mapping(item, where, {"id", "label"})
    return Desk(
        id=_identifier(fields["id"], f"{where}.id"),
        label=_text(fields["label"], f"{where}.label"),
        area_id=area_id,
        hidden=hidden,
    )


def _meeting_room(item: object, where: str) -> MeetingRoom:
    fields = _mapping(item, where, {"id", "name", "capacity"})
    capacity = fields["capacity"]
    if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
        raise LayoutError(f"{where}.capacity must be a whole number of at least 1.")
    return MeetingRoom(
        id=_identifier(fields["id"], f"{where}.id"),
        name=_text(fields["name"], f"{where}.name"),
        capacity=capacity,
    )


def _require_unique_ids(
    areas: tuple[Area, ...], rooms: tuple[MeetingRoom, ...], smoke: Desk
) -> None:
    ids = [area.id for area in areas]
    ids += [desk.id for area in areas for desk in area.desks]
    ids += [room.id for room in rooms]
    ids.append(smoke.id)
    for identifier in ids:
        if ids.count(identifier) > 1:
            raise LayoutError(
                f"The id {identifier!r} is used more than once. Every area, desk and room "
                "needs its own id."
            )
