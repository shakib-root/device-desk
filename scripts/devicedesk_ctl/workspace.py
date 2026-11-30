import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from devdriver import jsonv
from devicedesk_ctl.contract import CtlError, invoke

ROOT = Path(__file__).resolve().parent.parent.parent
HOME_KEY = "DEVICEDESK_CTL_HOME"
EVIDENCE_KEY = "DEVICEDESK_CTL_EVIDENCE"
PERSONA_OUTPUT_PREFIX = "feedback/"
EVIDENCE_KINDS = ("screenshot", "state", "state-diff", "trace", "log")


@dataclass(frozen=True, slots=True)
class Workspace:
    home: Path
    evidence: Path
    root: Path

    @property
    def server_file(self) -> Path:
        return self.home / "server.json"

    @property
    def database(self) -> Path:
        return self.home / "devicedesk.sqlite3"

    @property
    def server_log(self) -> Path:
        return self.home / "server.log"

    @property
    def session_file(self) -> Path:
        return self.home / "session.json"

    @property
    def page_file(self) -> Path:
        return self.home / "page.json"

    @property
    def browser_log_file(self) -> Path:
        return self.home / "browser-log.json"

    @property
    def manifest_file(self) -> Path:
        return self.evidence / "manifest.json"


def workspace_from_environment(environ: Mapping[str, str] | None = None) -> Workspace:
    source = os.environ if environ is None else environ
    return Workspace(
        home=Path(source.get(HOME_KEY, str(ROOT / ".devicedesk-ctl"))),
        evidence=Path(source.get(EVIDENCE_KEY, str(ROOT / ".evidence"))),
        root=ROOT,
    )


def read_json(path: Path) -> jsonv.JSON:
    return jsonv.parse(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: jsonv.JSON) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json_if_present(path: Path) -> jsonv.JSON:
    if not path.exists():
        return None
    return read_json(path)


def evidence_file(workspace: Workspace, name: str, next_command: str) -> Path:
    candidate = Path(name)
    if candidate.is_absolute() or ".." in candidate.parts or not candidate.parts:
        raise CtlError(
            f"'{name}' isn't a path inside .evidence/. Give a plain relative name such as "
            "'hall-desktop.png'.",
            next_command,
        )
    return workspace.evidence / candidate


def unused_name(workspace: Workspace, stem: str, suffix: str) -> str:
    candidate = f"{stem}{suffix}"
    number = 1
    while (workspace.evidence / candidate).exists():
        number += 1
        candidate = f"{stem}-{number}{suffix}"
    return candidate


def record_evidence(
    workspace: Workspace, kind: str, path: str, viewport: str | None, note: str
) -> None:
    if kind not in EVIDENCE_KINDS:
        raise ValueError(f"unknown Evidence kind '{kind}'")
    items = [item for item in _manifest_items(workspace) if jsonv.obj(item).get("path") != path]
    items.append({"kind": kind, "path": path, "viewport": viewport, "note": note})
    write_json(workspace.manifest_file, {"items": items})


def _manifest_items(workspace: Workspace) -> list[jsonv.JSON]:
    if not workspace.manifest_file.exists():
        return []
    try:
        return jsonv.arr(jsonv.obj(read_json(workspace.manifest_file)).get("items"))
    except (TypeError, ValueError) as error:
        raise CtlError(
            f"{workspace.manifest_file} is malformed ({error}). Delete it and capture again.",
            invoke("cleanup", "--dry-run"),
        ) from error
