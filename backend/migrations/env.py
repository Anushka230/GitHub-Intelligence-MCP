"""Alembic environment.

Two ways in:
  * the backend migrates itself at startup and passes its open connection in config.attributes["connection"]
  * the command line (`alembic upgrade head`) builds an engine from DATABASE_URL
"""

import asyncio
import os

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from backend.config import DEFAULT_DATABASE_URL
from backend.db import models  # noqa: F401  (registers the tables)
from backend.db.base import Base

config = context.config
target_metadata = Base.metadata


def _run(connection: Connection) -> None:
    # render_as_batch: SQLite can't ALTER most things, batch mode copies the table instead
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def _run_online_cli() -> None:
    url = os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL
    engine = create_async_engine(url, poolclass=pool.NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


connection = config.attributes.get("connection")
if context.is_offline_mode():
    context.configure(
        url=os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL,
        target_metadata=target_metadata, literal_binds=True, render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()
elif connection is not None:
    _run(connection)
else:
    asyncio.run(_run_online_cli())
