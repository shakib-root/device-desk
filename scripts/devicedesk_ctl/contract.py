from collections.abc import Mapping

from devdriver import jsonv

INVOCATION = "uv run python scripts/devicedesk-ctl"

type Result = dict[str, jsonv.JSON]


class Args:
    def __init__(self, values: Mapping[str, object]) -> None:
        self._values = values

    def text(self, name: str) -> str:
        value = self._values.get(name)
        if isinstance(value, str):
            return value
        raise KeyError(f"option '{name}' is missing")

    def maybe(self, name: str) -> str | None:
        value = self._values.get(name)
        return value if isinstance(value, str) and value else None

    def number(self, name: str) -> int | None:
        value = self._values.get(name)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    def flag(self, name: str) -> bool:
        return self._values.get(name) is True


def invoke(*parts: str) -> str:
    return " ".join((INVOCATION, *parts))


class CtlError(Exception):
    def __init__(self, message: str, next_command: str) -> None:
        super().__init__(message)
        self.message = message
        self.next_command = next_command


def failure(error: CtlError) -> Result:
    return {
        "ok": False,
        "summary": error.message,
        "error": error.message,
        "next": error.next_command,
    }
