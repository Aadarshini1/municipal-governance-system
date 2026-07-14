"""
app/core/database.py

Async SQLAlchemy engine + session factory, and the FastAPI dependency
(`get_db`) every repository uses to obtain a request-scoped session.

One engine per process (created once), one session per request (created and
closed by the dependency) — this is the standard pattern that avoids both
connection-pool exhaustion and cross-request session leakage.
"""

from collections.abc import AsyncGenerator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

settings = get_settings()

engine = create_async_engine(
    str(settings.database_url),
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_pre_ping=True,  # detects stale connections before using them
    echo=settings.debug,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def get_sync_engine() -> Engine:
    """
    A handful of components (notably gis_module.ward_detection_service,
    built in Module 5 before the rest of the backend standardized on async
    SQLAlchemy) use a synchronous Engine by design — the ward-boundary
    cache refresh they do is infrequent (every 15 min) and was written
    against plain sqlalchemy+shapely without an async dependency.

    KNOWN LIMITATION, flagged rather than hidden: calling this from inside
    an async request handler blocks the event loop for the duration of the
    (rare) cache refresh. Acceptable for now given the refresh interval and
    request volume this system targets; if it becomes a bottleneck under
    real load, wrap the refresh in `asyncio.to_thread(...)` or migrate
    ward_detection_service to asyncpg — tracked as a Module 16/17 hardening
    item, not fixed silently here.
    """
    sync_url = str(settings.database_url).replace("postgresql+asyncpg://", "postgresql+psycopg2://")
    return create_engine(sync_url, pool_pre_ping=True)


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency: yields a session, commits on clean exit, rolls back
    and re-raises on exception, always closes. Routers/services never manage
    transactions manually — they depend on this.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
