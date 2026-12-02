import sqlite3
from contextlib import closing
from pathlib import Path

BUSY_SECONDS = 30.0

MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE members (
        id TEXT PRIMARY KEY,
        email TEXT NOT NULL,
        display_name TEXT NOT NULL,
        last_seen TEXT NOT NULL
    );
    CREATE TABLE bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL CHECK (kind IN ('desk', 'room')),
        space_id TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        local_date TEXT NOT NULL,
        starts_at TEXT,
        ends_at TEXT,
        status TEXT NOT NULL CHECK (status IN ('active', 'cancelled')),
        cancelled_by TEXT CHECK (cancelled_by IN ('owner', 'admin')),
        created_at TEXT NOT NULL,
        cancelled_at TEXT
    );
    CREATE UNIQUE INDEX one_active_desk_booking_per_desk_per_date
        ON bookings (space_id, local_date)
        WHERE kind = 'desk' AND status = 'active';
    CREATE UNIQUE INDEX one_active_desk_booking_per_member_per_date
        ON bookings (owner_id, local_date)
        WHERE kind = 'desk' AND status = 'active';
    """,
    """
    CREATE TABLE blocks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        scope TEXT NOT NULL,
        from_date TEXT NOT NULL,
        to_date TEXT NOT NULL,
        created_by TEXT NOT NULL,
        created_at TEXT NOT NULL,
        lifted_at TEXT,
        CHECK (to_date >= from_date)
    );
    CREATE INDEX blocks_by_dates ON blocks (from_date, to_date) WHERE lifted_at IS NULL;
    """,
)


def connect(database: Path) -> sqlite3.Connection:
    return sqlite3.connect(database, timeout=BUSY_SECONDS, isolation_level=None)


def migrate(database: Path) -> None:
    with closing(connect(database)) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        row = connection.execute("PRAGMA user_version").fetchone()
        applied = int(row[0])
        for number, script in enumerate(MIGRATIONS[applied:], start=applied + 1):
            connection.executescript(
                f"BEGIN IMMEDIATE;{script}PRAGMA user_version = {number};COMMIT;"
            )
