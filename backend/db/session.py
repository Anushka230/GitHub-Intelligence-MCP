"""Engine and session factory. One Database object per application, created in the lifespan."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import event, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from backend.db.base import Base
from backend.db import models  # noqa: F401  (registers the tables)


class Database:
    def __init__(self, url: str) -> None:
        parsed = make_url(url)
        if parsed.get_backend_name() != "sqlite":
            raise ValueError("Only SQLite is supported.")
        if parsed.database and parsed.database != ":memory:":
            Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        self.engine: AsyncEngine = create_async_engine(url)

        @event.listens_for(self.engine.sync_engine, "connect")
        def _pragmas(connection, _record):  # pragma: no cover - runs for every new connection
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")  # SQLite ignores foreign keys unless asked
            cursor.execute("PRAGMA journal_mode=WAL")  # readers do not block the writer
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def create_tables(self) -> None:
        """Plain create_all, no migration history. Kept for tests of the models, the backend uses migrate()."""
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async def migrate(self) -> None:
        """Bring the schema to the newest version with Alembic.

        A database made by an older backend (create_all, so tables but no version table) matches the first
        migration exactly, it is stamped with it first and then upgraded like any other.
        """
        async with self.engine.begin() as connection:
            await connection.run_sync(_migrate)

    def session(self) -> AsyncSession:
        return self.sessions()

    async def ping(self) -> None:
        from sqlalchemy import text

        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def dispose(self) -> None:
        await self.engine.dispose()


def alembic_config() -> Config:
    config = Config()  # no alembic.ini needed, so this also works in the Docker image
    config.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "migrations"))
    return config


def _migrate(connection) -> None:
    config = alembic_config()
    config.attributes["connection"] = connection
    tables = set(inspect(connection).get_table_names())
    if "conversations" in tables and "alembic_version" not in tables:
        command.stamp(config, FIRST_REVISION)
    command.upgrade(config, "head")


FIRST_REVISION = "0001"
