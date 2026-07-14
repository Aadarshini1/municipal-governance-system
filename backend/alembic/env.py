"""
alembic/env.py

Wires Alembic to the app's settings (so it reads the same DATABASE_URL as
the running app — no separate migration-only config to drift out of sync)
and to Base.metadata for autogenerate support.

NOTE: schema.sql (Module 3) is the authoritative baseline for the initial
schema. Alembic is used for *incremental* migrations from that baseline
going forward (e.g. `alembic revision --autogenerate -m "add X column"`),
not to regenerate the whole schema from scratch.
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.database import Base

# Import all module models here so Base.metadata is fully populated for autogenerate.
from app.modules.departments.models import Department  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

settings = get_settings()
config.set_main_option("sqlalchemy.url", str(settings.database_url))


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = create_async_engine(str(settings.database_url))
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
