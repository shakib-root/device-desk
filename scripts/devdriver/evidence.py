from typing import Literal

from devdriver import jsonv

type Kind = Literal["ui", "code", "docs"]

UI_SUFFIXES = (".html", ".jinja", ".j2", ".css", ".svg", ".js", "layout.yaml")
UI_PARTS = ("/templates/", "/static/")
UI_PREFIXES = ("layout/",)
NEVER_UI_PREFIXES = ("docs/", ".claude/", "verification/")
DOCS_PREFIXES = (*NEVER_UI_PREFIXES, "gallery/", "feedback/")
DOCS_SUFFIXES = (".md",)
ITEM_KINDS = frozenset({"screenshot", "state", "state-diff", "trace", "log"})


def is_ui(path: str) -> bool:
    if path.startswith(NEVER_UI_PREFIXES):
        return False
    return (
        path.startswith(UI_PREFIXES)
        or any(part in path for part in UI_PARTS)
        or path.endswith(UI_SUFFIXES)
    )


def is_docs(path: str) -> bool:
    return path.startswith(DOCS_PREFIXES) or path.endswith(DOCS_SUFFIXES)


def classify(paths: list[str]) -> Kind:
    if any(is_ui(p) for p in paths):
        return "ui"
    if paths and all(is_docs(p) for p in paths):
        return "docs"
    return "code"


def problems(manifest: jsonv.JSON, kind: Kind, present: set[str]) -> list[str]:
    if kind == "docs":
        return []
    try:
        items = [jsonv.obj(item) for item in jsonv.arr(jsonv.obj(manifest).get("items"))]
    except TypeError as error:
        return [
            f"manifest.json is malformed ({error}). Write it as "
            '{"items": [{"kind": ..., "path": ..., "viewport": ..., "note": ...}]}; '
            "see docs/process/evidence.md."
        ]
    found: list[str] = []
    if not items:
        found.append(
            "The manifest lists no Evidence. Capture it with devicedesk-ctl "
            "(screenshot, state, trace) so it lands in .evidence/."
        )
    viewports: set[str] = set()
    for index, item in enumerate(items):
        kind_value = item.get("kind")
        path_value = item.get("path")
        item_kind = kind_value if isinstance(kind_value, str) else ""
        path = path_value if isinstance(path_value, str) else ""
        if item_kind not in ITEM_KINDS:
            allowed = ", ".join(sorted(ITEM_KINDS))
            found.append(f"Item {index} has kind {item_kind!r}; use one of: {allowed}.")
        if not path or path not in present:
            found.append(
                f"Item {index} points at {path!r}, which isn't in the published Evidence. "
                "Paths are relative to .evidence/."
            )
        if item_kind == "screenshot":
            viewport = item.get("viewport")
            if isinstance(viewport, str):
                viewports.add(viewport)
    if kind == "ui":
        for needed in ("desktop", "phone"):
            if needed not in viewports:
                found.append(
                    f"This PR changes the UI but has no {needed} screenshot. Run: "
                    f"devicedesk-ctl screenshot <path> --viewport {needed}"
                )
    return found
