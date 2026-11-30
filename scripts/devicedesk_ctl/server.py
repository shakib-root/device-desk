import contextlib
import http.client
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from devdriver import jsonv
from devicedesk_ctl.output import CtlError, ctl
from devicedesk_ctl.workspace import ROOT, Workspace, read_json, write_json

HOST = "127.0.0.1"
DEFAULT_PORT = 8000
START_TIMEOUT_SECONDS = 30
STOP_TIMEOUT_SECONDS = 10


@dataclass(frozen=True, slots=True)
class ServerRecord:
    pid: int
    port: int
    sha: str

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.port}"


def checkout_sha() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else "unknown"


def _get(url: str, path: str) -> tuple[int, str] | None:
    parsed = urlparse(url)
    connection = http.client.HTTPConnection(parsed.hostname or HOST, parsed.port or 80, timeout=5)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read().decode("utf-8", errors="replace")
    except OSError, http.client.HTTPException:
        return None
    finally:
        connection.close()


def fetch_version(url: str) -> str | None:
    reply = _get(url, "/api/version")
    if reply is None or reply[0] != 200:
        return None
    try:
        sha = jsonv.obj(jsonv.parse(reply[1])).get("sha")
    except ValueError, TypeError:
        return None
    return sha if isinstance(sha, str) else None


def login_page_status(url: str) -> int | None:
    reply = _get(url, "/login")
    return None if reply is None else reply[0]


def read_record(workspace: Workspace) -> ServerRecord | None:
    if not workspace.server_file.is_file():
        return None
    data = jsonv.obj(read_json(workspace.server_file))
    return ServerRecord(
        pid=jsonv.integer(data.get("pid")),
        port=jsonv.integer(data.get("port")),
        sha=jsonv.text(data.get("sha"), "unknown"),
    )


def is_alive(pid: int) -> bool:
    try:
        reaped, _ = os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        pass
    else:
        if reaped == pid:
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running_record(workspace: Workspace) -> ServerRecord | None:
    record = read_record(workspace)
    if record is not None and is_alive(record.pid):
        return record
    return None


def port_is_open(port: int) -> bool:
    try:
        socket.create_connection((HOST, port), timeout=0.5).close()
    except OSError:
        return False
    return True


def start(workspace: Workspace, port: int, sha: str) -> ServerRecord:
    existing = running_record(workspace)
    if existing is not None:
        return existing
    if port_is_open(port):
        raise CtlError(
            f"Port {port} is already in use by a server that devicedesk-ctl did not start.",
            ctl("serve", "--port", str(port + 1)),
        )
    workspace.home.mkdir(parents=True, exist_ok=True)
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "DEVICEDESK_ENV": "development",
        "DEVICEDESK_TEST_LOGIN": "1",
        "DEVICEDESK_DATABASE": str(workspace.database),
        "DEVICEDESK_HOST": HOST,
        "DEVICEDESK_PORT": str(port),
        "DEVICEDESK_GIT_SHA": sha,
    }
    with workspace.server_log.open("ab") as log:
        process = subprocess.Popen(
            [str(Path(sys.executable).parent / "devicedesk")],
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    record = ServerRecord(pid=process.pid, port=port, sha=sha)
    write_json(workspace.server_file, {"pid": record.pid, "port": record.port, "sha": record.sha})
    _wait_until_listening(workspace, record)
    return record


def _wait_until_listening(workspace: Workspace, record: ServerRecord) -> None:
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if not is_alive(record.pid):
            break
        if port_is_open(record.port):
            return
        time.sleep(0.2)
    stop(workspace)
    raise CtlError(
        "The app did not start listening. Its output is in the server log.",
        ctl("server-log", "--tail", "40"),
    )


def stop(workspace: Workspace) -> bool:
    record = read_record(workspace)
    workspace.server_file.unlink(missing_ok=True)
    if record is None or not is_alive(record.pid):
        return False
    with contextlib.suppress(ProcessLookupError):
        os.killpg(os.getpgid(record.pid), signal.SIGTERM)
    deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
    while time.monotonic() < deadline and is_alive(record.pid):
        time.sleep(0.1)
    if is_alive(record.pid):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(os.getpgid(record.pid), signal.SIGKILL)
    return True


def delete_database(workspace: Workspace) -> None:
    for suffix in ("", "-wal", "-shm"):
        Path(f"{workspace.database}{suffix}").unlink(missing_ok=True)


def port_of(url: str) -> int:
    return urlparse(url).port or DEFAULT_PORT


def remove_home(workspace: Workspace) -> None:
    if workspace.home.is_dir():
        shutil.rmtree(workspace.home)


def tail_lines(path: Path, count: int) -> list[str]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return lines[-count:] if count > 0 else []
