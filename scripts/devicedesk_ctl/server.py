import http.client
import os
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from devdriver import jsonv
from devicedesk_ctl.contract import CtlError, invoke
from devicedesk_ctl.workspace import Workspace, read_json_if_present, write_json

HOST = "127.0.0.1"
STARTUP_SECONDS = 30
STOP_SECONDS = 10
ENVIRONMENT_PREFIXES = ("DEVICEDESK_", "GIT_SHA")


class UnreachableError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class ServerInfo:
    pid: int
    port: int
    url: str
    git_sha: str

    def to_json(self) -> jsonv.JSON:
        return {"pid": self.pid, "port": self.port, "url": self.url, "git_sha": self.git_sha}


def get(url: str, timeout: float = 3.0) -> tuple[int, str]:
    parts = urlsplit(url)
    if parts.hostname is None:
        raise UnreachableError(f"'{url}' has no host")
    connection_class = (
        http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    )
    connection = connection_class(parts.hostname, parts.port, timeout=timeout)
    target = parts.path or "/"
    if parts.query:
        target = f"{target}?{parts.query}"
    try:
        connection.request("GET", target)
        response = connection.getresponse()
        return response.status, response.read().decode("utf-8", errors="replace")
    except OSError as error:
        raise UnreachableError(f"{url} didn't answer: {error}") from error
    finally:
        connection.close()


def running_git_sha(url: str) -> str:
    status, body = get(f"{url.rstrip('/')}/api/version")
    if status != 200:
        raise UnreachableError(
            f"{url}/api/version answered HTTP {status}, so this isn't DeviceDesk"
        )
    try:
        sha = jsonv.obj(jsonv.parse(body)).get("git_sha")
    except (TypeError, ValueError) as error:
        raise UnreachableError(f"{url}/api/version didn't return JSON: {error}") from error
    return sha if isinstance(sha, str) else "unknown"


def read_server(workspace: Workspace) -> ServerInfo | None:
    try:
        raw = read_json_if_present(workspace.server_file)
    except ValueError:
        return None
    if raw is None:
        return None
    try:
        record = jsonv.obj(raw)
        return ServerInfo(
            pid=jsonv.integer(record.get("pid")),
            port=jsonv.integer(record.get("port")),
            url=jsonv.text(record.get("url")),
            git_sha=jsonv.text(record.get("git_sha"), "unknown"),
        )
    except TypeError:
        return None


def target_url(workspace: Workspace, override: str | None) -> str:
    if override:
        return override.rstrip("/")
    server = read_server(workspace)
    if server is None:
        raise CtlError(
            "No app is running for devicedesk-ctl. Start one with reset, "
            "or point at another app with --url.",
            invoke("reset"),
        )
    return server.url


def alive(pid: int) -> bool:
    try:
        finished, _ = os.waitpid(pid, os.WNOHANG)
        if finished == pid:
            return False
    except ChildProcessError:
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def stop(workspace: Workspace) -> bool:
    server = read_server(workspace)
    if server is None or not alive(server.pid):
        return False
    os.kill(server.pid, signal.SIGTERM)
    deadline = time.monotonic() + STOP_SECONDS
    while time.monotonic() < deadline:
        if not alive(server.pid):
            return True
        time.sleep(0.1)
    os.kill(server.pid, signal.SIGKILL)
    while alive(server.pid):
        time.sleep(0.05)
    return True


def checkout_git_sha(root: Path) -> str:
    done = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
    )
    sha = done.stdout.strip()
    return sha if done.returncode == 0 and sha else "unknown"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind((HOST, 0))
        return int(probe.getsockname()[1])


def start(workspace: Workspace, port: int | None) -> ServerInfo:
    entry_point = Path(sys.executable).parent / "devicedesk"
    if not entry_point.exists():
        raise CtlError(
            f"The devicedesk entry point is missing at {entry_point}. Install the project first.",
            "uv sync",
        )
    chosen = port or free_port()
    git_sha = checkout_git_sha(workspace.root)
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith(ENVIRONMENT_PREFIXES)
    }
    environment.update(
        {
            "DEVICEDESK_ENV": "development",
            "DEVICEDESK_TEST_LOGIN": "1",
            "DEVICEDESK_DATABASE": str(workspace.database),
            "DEVICEDESK_HOST": HOST,
            "DEVICEDESK_PORT": str(chosen),
            "GIT_SHA": git_sha,
        }
    )
    workspace.home.mkdir(parents=True, exist_ok=True)
    with workspace.server_log.open("wb") as log:
        process = subprocess.Popen(
            [str(entry_point)],
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            cwd=workspace.root,
        )
    url = f"http://{HOST}:{chosen}"
    info = ServerInfo(pid=process.pid, port=chosen, url=url, git_sha=git_sha)
    write_json(workspace.server_file, info.to_json())
    _wait_until_ready(workspace, process, info)
    return info


def _wait_until_ready(
    workspace: Workspace, process: subprocess.Popen[bytes], info: ServerInfo
) -> None:
    deadline = time.monotonic() + STARTUP_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            workspace.server_file.unlink(missing_ok=True)
            raise CtlError(
                f"The app exited while starting (code {process.returncode}).",
                invoke("server-log", "--tail", "50"),
            )
        try:
            running_git_sha(info.url)
        except UnreachableError:
            time.sleep(0.2)
        else:
            return
    stop(workspace)
    raise CtlError(
        f"The app didn't answer on {info.url} within {STARTUP_SECONDS} seconds.",
        invoke("server-log", "--tail", "50"),
    )
