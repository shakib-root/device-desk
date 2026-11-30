import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from devicedesk.ops._migrations import migration_status


@dataclass(frozen=True, slots=True)
class CheckResult:
    ok: bool
    detail: str


type Check = Callable[[], CheckResult]


def database_check(database: Path) -> Check:
    def check() -> CheckResult:
        try:
            connection = sqlite3.connect(f"file:{database}?mode=rw", uri=True, timeout=2)
        except sqlite3.Error as error:
            return CheckResult(False, f"Can't open {database}: {error}")
        try:
            connection.execute("SELECT 1").fetchone()
        except sqlite3.Error as error:
            return CheckResult(False, f"Can't query {database}: {error}")
        finally:
            connection.close()
        return CheckResult(True, f"Opened {database}")

    return check


def migrations_check(database: Path) -> Check:
    def check() -> CheckResult:
        try:
            status = migration_status(database)
        except sqlite3.Error as error:
            return CheckResult(False, f"Can't read the migration state: {error}")
        if status.up_to_date:
            return CheckResult(True, f"At {status.head}")
        applied = status.current or "none"
        return CheckResult(False, f"At {applied}, but the code expects {status.head}")

    return check
