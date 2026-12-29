"""Async SQLAlchemy 2.x database infrastructure for HunarVerse AI."""

from __future__ import annotations

from collections.abc import AsyncIterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from backend.app.core.exceptions import ConfigurationError


class Base(DeclarativeBase):
    """Declarative base class for all SQLAlchemy ORM models."""


def normalize_database_url(database_url: str) -> str:
    """
    Input:
        database_url (str):
            Raw database connection URL (e.g., hosted Neon `postgresql://...` URL,
            `postgresql+asyncpg://...`, or `sqlite+aiosqlite:///:memory:` for unit tests).

    Processing:
        1. Strip surrounding whitespace and reject empty URLs.
        2. Convert `postgres://` or `postgresql://` scheme to `postgresql+asyncpg://`.
        3. For PostgreSQL URLs, convert `sslmode` query param to `ssl` and remove
           `channel_binding` (not supported by `asyncpg`).
        4. Reassemble and return the normalized URL.

    Output:
        str:
            Async SQLAlchemy-compatible database URL.

    Edge Cases Considered:
        - Rejects empty or whitespace-only URLs with ConfigurationError.
        - Leaves SQLite URLs unchanged for unit testing.
        - Supports hosted Neon URLs pasted directly with `sslmode=require&channel_binding=require`.
    """
    cleaned = database_url.strip()
    if not cleaned:
        raise ConfigurationError(
            message="Database URL cannot be empty.",
            details={"setting": "POSTGRES_DSN"},
        )

    parts = urlsplit(cleaned)
    scheme = parts.scheme

    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"

    if scheme.startswith("postgresql+asyncpg"):
        query_items = parse_qsl(parts.query, keep_blank_values=True)
        normalized_query: list[tuple[str, str]] = []
        for key, value in query_items:
            lowered = key.lower()
            if lowered == "channel_binding":
                continue
            if lowered == "sslmode":
                normalized_query.append(("ssl", value))
            else:
                normalized_query.append((key, value))
        query = urlencode(normalized_query)
        return urlunsplit((scheme, parts.netloc, parts.path, query, parts.fragment))

    return cleaned


def create_database_engine(database_url: str, echo: bool = False) -> AsyncEngine:
    """
    Input:
        database_url (str):
            Database connection URL (hosted PostgreSQL/Neon URL or SQLite async URL).
        echo (bool):
            When True, SQLAlchemy logs emitted SQL statements.

    Processing:
        1. Normalize the URL via `normalize_database_url()` so hosted Neon URLs work cleanly.
        2. Disable `asyncpg` statement caching when connecting through a PgBouncer pooler
           hostname (`-pooler.` in netloc).
        3. Create and return an async SQLAlchemy engine configured with `pool_pre_ping=True`.

    Output:
        AsyncEngine:
            Configured async database engine.

    Edge Cases Considered:
        - Rejects empty or whitespace-only database URLs with ConfigurationError.
        - Prevents PgBouncer prepared-statement errors on Neon pooled endpoints.
        - Avoids passing PostgreSQL-only `connect_args` when using SQLite for unit tests.
    """
    normalized_url = normalize_database_url(database_url)
    engine_kwargs: dict[str, object] = {
        "echo": echo,
        "pool_pre_ping": True,
    }
    if normalized_url.startswith("postgresql+asyncpg"):
        connect_args: dict[str, int] = {}
        netloc = urlsplit(normalized_url).netloc
        if "-pooler." in netloc or "pooler" in netloc:
            connect_args["statement_cache_size"] = 0
        engine_kwargs["connect_args"] = connect_args
        engine_kwargs["pool_size"] = 3
        engine_kwargs["max_overflow"] = 2
        engine_kwargs["pool_recycle"] = 300

    return create_async_engine(normalized_url, **engine_kwargs)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """
    Input:
        engine (AsyncEngine):
            Initialized async SQLAlchemy engine.

    Processing:
        1. Build an `async_sessionmaker` bound to `engine` with
           `expire_on_commit=False` and `autoflush=False`.

    Output:
        async_sessionmaker[AsyncSession]:
            Factory callable that creates managed AsyncSession instances.

    Edge Cases Considered:
        - Setting `expire_on_commit=False` prevents lazy-load errors when reading
          attributes after committing a transaction in async code.
    """
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


async def get_database_session(request: Request) -> AsyncIterator[AsyncSession]:
    """
    Input:
        request (Request):
            Incoming FastAPI request used to retrieve `app.state.db_session_factory`.

    Processing:
        1. Retrieve the session factory from `request.app.state`.
        2. Raise ConfigurationError if the database is not configured/initialized.
        3. Open an AsyncSession, yield it to the endpoint, rollback on unhandled error,
           and close automatically on exit.

    Output:
        AsyncIterator[AsyncSession]:
            Request-scoped async database session.

    Edge Cases Considered:
        - Fails clearly with ConfigurationError when `POSTGRES_DSN` is not configured.
        - Rolls back active transactions if an exception propagates from the handler.
    """
    factory = getattr(request.app.state, "db_session_factory", None)
    if factory is None:
        raise ConfigurationError(
            message="Database is not configured. Set POSTGRES_DSN in .env.",
            details={"component": "database"},
        )

    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def check_database_connection(engine: AsyncEngine) -> bool:
    """
    Input:
        engine (AsyncEngine):
            Initialized async SQLAlchemy engine to probe.

    Processing:
        1. Acquire a connection from the engine.
        2. Execute a lightweight `SELECT 1` health query.
        3. Return True if the query succeeds, False if any connection error occurs.

    Output:
        bool:
            True when the database responds to `SELECT 1`, False otherwise.

    Edge Cases Considered:
        - Returns False cleanly instead of raising when PostgreSQL is unreachable.
    """
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def close_database_engine(engine: AsyncEngine) -> None:
    """
    Input:
        engine (AsyncEngine):
            Active async SQLAlchemy engine to dispose.

    Processing:
        1. Call `await engine.dispose()` to close all pooled connections cleanly.

    Output:
        None: Releases all underlying database pool resources.

    Edge Cases Considered:
        - Safe to call during FastAPI lifespan shutdown.
    """
    await engine.dispose()
