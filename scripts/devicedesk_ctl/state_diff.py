from devdriver import jsonv
from devicedesk_ctl.contract import CtlError, Result, invoke


def spaces_by_id(state: jsonv.JSON, label: str) -> dict[str, jsonv.JSON]:
    try:
        spaces = jsonv.arr(jsonv.obj(state).get("spaces"))
        return {jsonv.text(jsonv.obj(space)["id"]): space for space in spaces}
    except (TypeError, KeyError) as error:
        raise CtlError(
            f"{label} isn't a State: it needs a 'spaces' list whose items have an 'id'. "
            "Capture one with the state command and diff against that.",
            invoke("state"),
        ) from error


def diff_states(before: jsonv.JSON, after: jsonv.JSON) -> Result:
    old = spaces_by_id(before, "The earlier file")
    new = spaces_by_id(after, "The current State")
    changed: list[jsonv.JSON] = [
        {"id": space_id, "before": old[space_id], "after": space}
        for space_id, space in new.items()
        if space_id in old and old[space_id] != space
    ]
    added: list[jsonv.JSON] = [space for space_id, space in new.items() if space_id not in old]
    removed: list[jsonv.JSON] = [space for space_id, space in old.items() if space_id not in new]
    return {
        "before_date": _date(before),
        "after_date": _date(after),
        "changed": changed,
        "added": added,
        "removed": removed,
    }


def _date(state: jsonv.JSON) -> jsonv.JSON:
    return jsonv.obj(state).get("date")
