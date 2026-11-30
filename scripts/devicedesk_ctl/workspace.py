import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from devdriver import jsonv
from devicedesk_ctl.output import CtlError, ctl

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_URL = "http://127.0.0.1:8000"
HOME_KEY = "DEVICEDESK_CTL_HOME"
EVIDENCE_KEY = "DEVICEDESK_EVIDENCE"
URL_KEY = "DEVICEDESK_URL"

type EvidenceKind = Literal["screenshot", "state", "state-diff", "trace", "log"]
type Viewport = Literal["desktop", "phone"]


@dataclass(frozen=True, slots=True)
class Workspace:
    home: Path
    evidence: Path
    url: str

    @property
    def session_file(self) -> Path:
        return self.home / "session.json"

    @property
    def server_file(self) -> Path:
        return self.home / "server.json"

    @property
    def server_log(self) -> Path:
        return self.home / "server.log"

    @property
    def database(self) -> Path:
        return self.home / "devicedesk.sqlite3"

    @property
    def console_log(self) -> Path:
        return self.home / "console.jsonl"

    @property
    def network_log(self) -> Path:
        return self.home / "network.jsonl"

    @property
    def manifest(self) -> Path:
        return self.evidence / "manifest.json"


def resolve_workspace(
    home: str | None,
    evidence: str | None,
    url: str | None,
    environ: Mapping[str, str] | None = None,
) -> Workspace:
    env = os.environ if environ is None else environ
    home_path = Path(home or env.get(HOME_KEY) or ROOT / ".ctl")
    evidence_path = Path(evidence or env.get(EVIDENCE_KEY) or ROOT / ".evidence")
    chosen_url = url or env.get(URL_KEY) or _server_url(home_path) or DEFAULT_URL
    return Workspace(home_path, evidence_path, chosen_url.rstrip("/"))


def _server_url(home: Path) -> str | None:
    record = home / "server.json"
    if not record.is_file():
        return None
    port = jsonv.integer(jsonv.obj(jsonv.parse(record.read_text(encoding="utf-8"))).get("port"))
    return f"http://127.0.0.1:{port}" if port else None


def read_json(path: Path) -> jsonv.JSON:
    return jsonv.parse(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: jsonv.JSON) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def evidence_path(workspace: Workspace, relative: str) -> Path:
    target = (workspace.evidence / relative).resolve()
    if not target.is_relative_to(workspace.evidence.resolve()):
        raise CtlError(
            f"{relative} is outside the Evidence folder {workspace.evidence}. Evidence is "
            "published from there, so give a path inside it.",
            ctl("screenshot", Path(relative).name, "--viewport", "desktop"),
        )
    return target


def unused_name(workspace: Workspace, stem: str, suffix: str) -> str:
    candidate = f"{stem}{suffix}"
    counter = 2
    while (workspace.evidence / candidate).exists():
        candidate = f"{stem}-{counter}{suffix}"
        counter += 1
    return candidate


def record_evidence(
    workspace: Workspace,
    kind: EvidenceKind,
    relative: str,
    viewport: Viewport | None,
    note: str,
) -> None:
    items: list[jsonv.JSON] = []
    if workspace.manifest.is_file():
        existing = jsonv.obj(read_json(workspace.manifest)).get("items")
        items = [item for item in jsonv.arr(existing) if jsonv.obj(item).get("path") != relative]
    items.append(
        cast("jsonv.JSON", {"kind": kind, "path": relative, "viewport": viewport, "note": note})
    )
    write_json(workspace.manifest, {"items": items})
