from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings
from app.core.logging import setup_logging


class Database:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        engine_kwargs: dict = {
            "echo": settings.db_echo,
            "pool_pre_ping": True,
            "future": True,
        }
        if settings.is_sqlite:
            engine_kwargs["connect_args"] = {"check_same_thread": False}
        else:
            engine_kwargs["pool_size"] = settings.db_pool_size
            engine_kwargs["max_overflow"] = settings.db_max_overflow

        self.engine: AsyncEngine = create_async_engine(settings.database_url, **engine_kwargs)

        if settings.is_sqlite:
            @event.listens_for(self.engine.sync_engine, "connect")
            def _sqlite_pragmas(dbapi_connection, _record) -> None:  # pragma: no cover - driver hook
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.close()

        self.session_factory = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()

    async def dispose(self) -> None:
        await self.engine.dispose()

    async def healthcheck(self) -> bool:
        from sqlalchemy import text

        try:
            async with self.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            return True
        except Exception:
            return False


@asynccontextmanager
async def transaction(session: AsyncSession) -> AsyncIterator[AsyncSession]:
    """Open a top-level transaction, or join the current service transaction.

    Service methods can compose freely. The outer owner commits exactly once.
    """
    depth = int(session.info.get("starino_tx_depth", 0))
    if depth > 0:
        session.info["starino_tx_depth"] = depth + 1
        try:
            yield session
        finally:
            session.info["starino_tx_depth"] = depth
        return

    if session.in_transaction():
        # A previous read autobegan a transaction. Reads are safe to commit here;
        # writes only happen through service methods that own the transaction.
        await session.commit()

    async with session.begin():
        session.info["starino_tx_depth"] = 1
        try:
            yield session
        finally:
            session.info["starino_tx_depth"] = 0


def configure_database(settings: Settings) -> Database:
    setup_logging(settings.log_level, settings.log_json)
    return Database(settings)
