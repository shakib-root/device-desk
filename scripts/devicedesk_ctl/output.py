import json
from dataclasses import dataclass, field
from typing import TextIO

from devdriver.jsonv import JSON

type Result = dict[str, JSON]

INVOCATION = "uv run python scripts/devicedesk-ctl"


def ctl(*parts: str) -> str:
    return " ".join((INVOCATION, *parts))


@dataclass
class CtlError(Exception):
    message: str
    next_command: str
    details: dict[str, JSON] = field(default_factory=dict[str, JSON])

    def __str__(self) -> str:
        return self.message

    def to_result(self) -> Result:
        return {"ok": False, "error": self.message, "next": self.next_command, **self.details}


def emit(result: Result, human: bool, out: TextIO) -> None:
    out.write(render_human(result) if human else json.dumps(result, indent=2, ensure_ascii=False))
    out.write("\n")


def render_human(result: Result) -> str:
    if result.get("ok") is False:
        lines = [f"Error: {result.get('error')}", f"Next: {result.get('next')}"]
        lines.extend(_fields(result, skip={"ok", "error", "next"}))
        return "\n".join(lines)
    return "\n".join(["OK", *_fields(result, skip={"ok"})])


def _fields(result: Result, skip: set[str]) -> list[str]:
    lines: list[str] = []
    for key, value in result.items():
        if key in skip:
            continue
        if key == "spaces" and isinstance(value, list):
            lines.extend(_space_lines(value))
        elif isinstance(value, dict | list):
            rendered = json.dumps(value, indent=2, ensure_ascii=False)
            lines.append(f"{key}: {rendered}")
        else:
            lines.append(f"{key}: {value}")
    return lines


def _space_lines(spaces: list[JSON]) -> list[str]:
    lines = ["spaces:"]
    for space in spaces:
        if not isinstance(space, dict):
            continue
        owner = space.get("owner")
        who = ""
        if isinstance(owner, dict):
            who = f"  {owner.get('initials')} ({owner.get('name')})"
        lines.append(f"  {space.get('id'):<10} {space.get('label'):<14} {space.get('state')}{who}")
    return lines
