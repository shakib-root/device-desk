import json
from typing import cast

type JSON = bool | int | float | str | list[JSON] | dict[str, JSON] | None


def parse(text: str) -> JSON:
    return cast("JSON", json.loads(text))


def dump(value: JSON) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False)


def obj(value: JSON) -> dict[str, JSON]:
    if isinstance(value, dict):
        return value
    raise TypeError(f"expected a JSON object, got {type(value).__name__}")


def arr(value: JSON) -> list[JSON]:
    if isinstance(value, list):
        return value
    raise TypeError(f"expected a JSON array, got {type(value).__name__}")


def text(value: JSON, default: str = "") -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return default
    raise TypeError(f"expected a JSON string, got {type(value).__name__}")


def integer(value: JSON, default: int = 0) -> int:
    if isinstance(value, bool):
        raise TypeError("expected a JSON integer, got a boolean")
    if isinstance(value, int):
        return value
    if value is None:
        return default
    raise TypeError(f"expected a JSON integer, got {type(value).__name__}")


def number(value: JSON, default: float = 0.0) -> float:
    if isinstance(value, bool):
        raise TypeError("expected a JSON number, got a boolean")
    if isinstance(value, int | float):
        return float(value)
    if value is None:
        return default
    raise TypeError(f"expected a JSON number, got {type(value).__name__}")


def strings(value: JSON) -> list[str]:
    return [text(item) for item in arr(value)]
