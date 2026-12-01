import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from devdriver import jsonv


class CommandError(RuntimeError):
    def __init__(self, args: list[str], code: int, out: str, err: str) -> None:
        super().__init__(f"{' '.join(args)} exited {code}: {err.strip() or out.strip()}")
        self.code = code
        self.out = out
        self.err = err


@dataclass(frozen=True)
class Output:
    code: int
    out: str
    err: str


NETWORK_RETRY_DELAYS = (30.0, 60.0, 120.0, 240.0, 300.0, 300.0)
NETWORK_FAILURE = re.compile(
    r"error connecting to|could not resolve host|failed to connect to"
    r"|i/o timeout|tls handshake timeout|connection reset by peer|network is unreachable",
    re.I,
)


def network_failure(message: str) -> bool:
    return NETWORK_FAILURE.search(message) is not None


def run(
    args: list[str],
    cwd: Path,
    *,
    check: bool = True,
    stdin: str | None = None,
    timeout: float = 600,
    sleep: Callable[[float], None] = time.sleep,
) -> Output:
    delays = iter(NETWORK_RETRY_DELAYS)
    while True:
        done = subprocess.run(
            args,
            cwd=cwd,
            input=stdin,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if done.returncode == 0 or not network_failure(done.stderr):
            break
        delay = next(delays, None)
        if delay is None:
            break
        sleep(delay)
    if check and done.returncode != 0:
        raise CommandError(args, done.returncode, done.stdout, done.stderr)
    return Output(done.returncode, done.stdout, done.stderr)


def gh_json(args: list[str], cwd: Path) -> jsonv.JSON:
    return jsonv.parse(run(["gh", *args], cwd).out or "null")


def git(args: list[str], cwd: Path, *, check: bool = True) -> str:
    return run(["git", *args], cwd, check=check).out.strip()
