import subprocess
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


def run(
    args: list[str],
    cwd: Path,
    *,
    check: bool = True,
    stdin: str | None = None,
    timeout: float = 600,
) -> Output:
    done = subprocess.run(
        args,
        cwd=cwd,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if check and done.returncode != 0:
        raise CommandError(args, done.returncode, done.stdout, done.stderr)
    return Output(done.returncode, done.stdout, done.stderr)


def gh_json(args: list[str], cwd: Path) -> jsonv.JSON:
    return jsonv.parse(run(["gh", *args], cwd).out or "null")


def git(args: list[str], cwd: Path, *, check: bool = True) -> str:
    return run(["git", *args], cwd, check=check).out.strip()
