import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from devdriver import evidence, jsonv

GUIDE = "See docs/process/evidence.md."


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)


def changed_files(base: str) -> list[str]:
    return git("diff", "--name-only", f"origin/{base}...HEAD").stdout.split()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Check a pull request's published Evidence")
    parser.add_argument("--base", default="main")
    parser.add_argument("--sha", required=True)
    parser.add_argument("--kind-only", action="store_true")
    args = parser.parse_args(argv)
    kind = evidence.classify(changed_files(args.base))
    if args.kind_only:
        print(kind)
        return 0
    print(f"Change kind: {kind}")
    if kind == "docs":
        print("Docs-only change: no Evidence required.")
        return 0
    prefix = f"sha/{args.sha}/"
    manifest = git("show", f"origin/evidence:{prefix}manifest.json")
    if manifest.returncode != 0:
        print(
            f"No Evidence published for {args.sha}. The driver publishes .evidence/ to the "
            f"evidence branch under {prefix} before opening the PR. {GUIDE}"
        )
        return 1
    listing = git("ls-tree", "-r", "--name-only", "origin/evidence", prefix).stdout.split()
    present = {path.removeprefix(prefix) for path in listing}
    try:
        parsed = jsonv.parse(manifest.stdout)
    except ValueError as error:
        print(f"manifest.json isn't valid JSON: {error}. {GUIDE}")
        return 1
    problems = evidence.problems(parsed, kind, present)
    for problem in problems:
        print(problem)
    if problems:
        print(GUIDE)
        return 1
    print("Evidence complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
