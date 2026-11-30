import subprocess
import sys

CHECKS: tuple[tuple[str, list[str]], ...] = (
    ("ruff lint", ["uv", "run", "ruff", "check", "."]),
    ("ruff format", ["uv", "run", "ruff", "format", "--check", "."]),
    ("pyright", ["uv", "run", "pyright"]),
    ("import-linter", ["uv", "run", "lint-imports"]),
    (
        "semgrep",
        ["uv", "run", "semgrep", "scan", "--config", ".semgrep", "--error", "--metrics=off", "-q"],
    ),
    (
        "semgrep rule tests",
        [
            "uv",
            "run",
            "semgrep",
            "--test",
            "--metrics=off",
            "--config",
            ".semgrep/rules.yml",
            ".semgrep/rules.py",
        ],
    ),
    ("fly limits", ["uv", "run", "python", "scripts/check_fly.py"]),
    ("no comments", ["uv", "run", "python", "scripts/check_no_comments.py"]),
    ("tests", ["uv", "run", "pytest"]),
)


def main() -> int:
    failed: list[str] = []
    for name, command in CHECKS:
        print(f"== {name}: {' '.join(command)}", flush=True)
        if subprocess.run(command, check=False).returncode != 0:
            failed.append(name)
    if failed:
        print(f"FAILED: {', '.join(failed)}. Fix these, then run: uv run python scripts/check.py")
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
