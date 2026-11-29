import sys
import tokenize
from pathlib import Path

ROOTS = ("src", "tests", "scripts")
GUIDANCE = (
    "Delete it. Say it in a name, a type, a test or the PR description instead. "
    "Suppressions (type: ignore, noqa, nosemgrep, pyright: ignore) are banned too: fix the cause."
)


def python_files(repo: Path) -> list[Path]:
    found: list[Path] = []
    for root in ROOTS:
        base = repo / root
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix == ".py" or (path.suffix == "" and is_python_script(path)):
                found.append(path)
    return found


def is_python_script(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            first = handle.readline()
    except OSError:
        return False
    return first.startswith(b"#!") and b"python" in first


def comment_lines(path: Path) -> list[int]:
    lines: list[int] = []
    with path.open("rb") as handle:
        for token in tokenize.tokenize(handle.readline):
            if token.type != tokenize.COMMENT:
                continue
            line = token.start[0]
            if line == 1 and token.string.startswith("#!"):
                continue
            lines.append(line)
    return lines


def main(argv: list[str]) -> int:
    repo = Path(argv[1]) if len(argv) > 1 else Path.cwd()
    problems = [
        f"{path.relative_to(repo)}:{line}: comment found. {GUIDANCE}"
        for path in python_files(repo)
        for line in comment_lines(path)
    ]
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
