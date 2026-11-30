import sqlite3
from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

MIGRATIONS = Path(__file__).parent / "migrations"
DATABASE_URL_ATTRIBUTE = "database_url"


@dataclass(frozen=True, slots=True)
class MigrationStatus:
    current: str | None
    head: str

    @property
    def up_to_date(self) -> bool:
        return self.current == self.head


def _config(database: Path | None) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    if database is not None:
        config.attributes[DATABASE_URL_ATTRIBUTE] = f"sqlite:///{database}"
    return config


def migration_head() -> str:
    head = ScriptDirectory.from_config(_config(None)).get_current_head()
    if head is None:
        raise RuntimeError("The migrations folder has no revisions.")
    return head


def migrate(database: Path) -> None:
    command.upgrade(_config(database), "head")


def migration_status(database: Path) -> MigrationStatus:
    head = migration_head()
    connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        rows = connection.execute("SELECT version_num FROM alembic_version").fetchall()
    except sqlite3.OperationalError:
        return MigrationStatus(None, head)
    finally:
        connection.close()
    current = str(rows[0][0]) if rows else None
    return MigrationStatus(current, head)
