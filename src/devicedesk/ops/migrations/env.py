from alembic import context
from sqlalchemy import create_engine

DATABASE_URL_ATTRIBUTE = "database_url"


def _database_url() -> str:
    supplied = context.config.attributes.get(DATABASE_URL_ATTRIBUTE)
    if isinstance(supplied, str):
        return supplied
    configured = context.config.get_main_option("sqlalchemy.url")
    if configured is None:
        raise RuntimeError("No database to migrate. Set sqlalchemy.url in alembic.ini.")
    return configured


def run_migrations_online() -> None:
    engine = create_engine(_database_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations_online()
