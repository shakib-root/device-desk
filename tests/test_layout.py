import pytest

from devicedesk.layout import LayoutError, load_layout, parse_layout

VALID = """
areas:
  - id: hall
    name: Hall
    desks:
      - {id: a1-d1, label: Desk 1}
      - {id: a1-d2, label: Desk 2}
meeting_rooms:
  - id: mr1
    name: Meeting Room
    capacity: 8
smoke_test_desk:
  id: smoke-d1
  label: Smoke-test Desk
"""

NO_DESKS = VALID.replace(
    "    desks:\n      - {id: a1-d1, label: Desk 1}\n      - {id: a1-d2, label: Desk 2}\n",
    "    desks: []\n",
)
NO_SMOKE_DESK = VALID.replace("smoke_test_desk:\n  id: smoke-d1\n  label: Smoke-test Desk\n", "")


def test_packaged_layout_has_the_agreed_areas_desks_and_room() -> None:
    layout = load_layout()

    assert [(area.id, area.name) for area in layout.areas] == [
        ("hall", "Hall"),
        ("square-room", "Square Room"),
    ]
    assert [desk.id for desk in layout.desks_in("hall")] == [f"a1-d{n}" for n in range(1, 11)]
    assert [desk.id for desk in layout.desks_in("square-room")] == [f"a2-d{n}" for n in range(1, 8)]
    assert [desk.label for desk in layout.desks_in("hall")] == [f"Desk {n}" for n in range(1, 11)]
    assert [(room.id, room.name, room.capacity) for room in layout.meeting_rooms] == [
        ("mr1", "Meeting Room", 8)
    ]


def test_smoke_test_desk_is_hidden_and_in_no_area() -> None:
    layout = load_layout()

    assert layout.smoke_test_desk.hidden
    assert layout.smoke_test_desk.area_id is None
    assert layout.smoke_test_desk.id not in [desk.id for desk in layout.visible_desks()]


def test_valid_layout_parses() -> None:
    layout = parse_layout(VALID)

    assert [desk.id for desk in layout.visible_desks()] == ["a1-d1", "a1-d2"]


@pytest.mark.parametrize(
    ("broken", "mentions"),
    [
        (VALID.replace("a1-d2", "a1-d1"), "a1-d1"),
        (VALID.replace("Desk 2", "Desk 1"), "Desk 1"),
        (VALID.replace("capacity: 8", "capacity: 0"), "capacity"),
        (VALID.replace("capacity: 8", "capacity: many"), "capacity"),
        (VALID.replace("id: mr1", "id: a1-d1"), "a1-d1"),
        (VALID.replace("id: smoke-d1", "id: a1-d2"), "a1-d2"),
        (VALID.replace("id: hall", "id: Big Hall"), "Big Hall"),
        (NO_DESKS, "hall"),
        (NO_SMOKE_DESK, "smoke_test_desk"),
        (VALID.replace("meeting_rooms:", "meeting_room:"), "meeting_room"),
        ("- just\n- a list\n", "mapping"),
        ("areas: [", "YAML"),
    ],
)
def test_bad_layout_data_is_refused_with_a_message_naming_the_problem(
    broken: str, mentions: str
) -> None:
    with pytest.raises(LayoutError) as refusal:
        parse_layout(broken)

    assert mentions in str(refusal.value)
