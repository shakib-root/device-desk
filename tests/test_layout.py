import json

import pytest

from devicedesk.layout import Layout, LayoutError, load_layout, parse_layout


def layout_data(
    *,
    desk_ids: tuple[str, ...] = ("a1-d1", "a1-d2"),
    area_id: str = "hall",
    capacity: int = 8,
    smoke_id: str | None = "smoke-d1",
    extra_key: str | None = None,
) -> dict[str, object]:
    data: dict[str, object] = {
        "areas": [
            {
                "id": area_id,
                "name": "Hall",
                "desks": [
                    {"id": desk_id, "label": f"Desk {number}"}
                    for number, desk_id in enumerate(desk_ids, start=1)
                ],
            }
        ],
        "meeting_rooms": {
            "name": "Meeting Room",
            "rooms": [{"id": "mr1", "label": "Meeting Room", "capacity": capacity}],
        },
    }
    if smoke_id is not None:
        data["smoke_test_desk"] = {"id": smoke_id, "label": "Smoke-test Desk"}
    if extra_key is not None:
        data[extra_key] = []
    return data


def parse(data: dict[str, object]) -> Layout:
    return parse_layout(json.dumps(data))


def refusal_message(data: dict[str, object]) -> str:
    with pytest.raises(LayoutError) as caught:
        parse(data)
    return str(caught.value)


def test_bundled_layout_has_the_hall_with_ten_desks() -> None:
    hall = load_layout().areas[0]
    assert hall.name == "Hall"
    assert [desk.id for desk in hall.desks] == [f"a1-d{n}" for n in range(1, 11)]
    assert [desk.label for desk in hall.desks] == [f"Desk {n}" for n in range(1, 11)]


def test_bundled_layout_has_the_square_room_with_seven_desks() -> None:
    square_room = load_layout().areas[1]
    assert square_room.name == "Square Room"
    assert [desk.id for desk in square_room.desks] == [f"a2-d{n}" for n in range(1, 8)]
    assert [desk.label for desk in square_room.desks] == [f"Desk {n}" for n in range(1, 8)]


def test_bundled_layout_has_one_meeting_room_seating_eight() -> None:
    meeting_rooms = load_layout().meeting_rooms
    assert meeting_rooms.name == "Meeting Room"
    assert [(room.id, room.capacity) for room in meeting_rooms.rooms] == [("mr1", 8)]


def test_smoke_test_desk_exists_but_is_not_a_visible_space() -> None:
    layout = load_layout()
    assert layout.smoke_test_desk.id not in layout.visible_space_ids
    assert len(layout.visible_space_ids) == 18


def test_a_valid_layout_is_accepted() -> None:
    assert parse(layout_data()).areas[0].desks[0].id == "a1-d1"


def test_duplicate_space_id_is_refused() -> None:
    message = refusal_message(layout_data(desk_ids=("a1-d1", "a1-d1")))
    assert "a1-d1" in message
    assert "layout.yaml" in message


def test_smoke_test_desk_id_cannot_collide_with_a_visible_space() -> None:
    assert "mr1" in refusal_message(layout_data(smoke_id="mr1"))


def test_area_without_desks_is_refused() -> None:
    assert "hall" in refusal_message(layout_data(desk_ids=()))


def test_meeting_room_capacity_must_be_positive() -> None:
    assert "capacity" in refusal_message(layout_data(capacity=0))


def test_missing_smoke_test_desk_is_refused() -> None:
    assert "smoke_test_desk" in refusal_message(layout_data(smoke_id=None))


def test_unknown_key_is_refused() -> None:
    assert "floors" in refusal_message(layout_data(extra_key="floors"))


def test_area_id_must_be_usable_in_a_url() -> None:
    assert "The Hall" in refusal_message(layout_data(area_id="The Hall"))


def test_text_that_is_not_yaml_is_refused() -> None:
    with pytest.raises(LayoutError):
        parse_layout("areas: [unclosed")


def test_text_that_is_not_a_mapping_is_refused() -> None:
    with pytest.raises(LayoutError):
        parse_layout("- just\n- a list\n")
