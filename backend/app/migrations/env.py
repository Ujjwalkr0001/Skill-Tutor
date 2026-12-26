"""Alembic async environment configuration for HunarVerse AI."""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from backend.app.core.config import get_settings
from backend.app.core.database import Base, normalize_database_url
from backend.app.modules.m02_learner_profile import models as _m02_models  # noqa: F401
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _resolve_database_url() -> str:
    """
    Input:
        None.

    Processing:
        1. Read `sqlalchemy.url` from Alembic config if explicitly set.
        2. Otherwise load `settings.database_url` from `.env` via `get_settings()`.
        3. Raise RuntimeError if no database URL is configured.

    Output:
        str:
            Async SQLAlchemy database connection URL.

    Edge Cases Considered:
        - Allows programmatic Alembic runs (e.g., integration tests) to override the URL.
    """
    configured_url = config.get_main_option("sqlalchemy.url")
    if configured_url:
        return normalize_database_url(configured_url)

    settings = get_settings()
    if settings.database_url is None:
        raise RuntimeError("POSTGRES_DSN is not set. Configure it in .env before running Alembic.")
    return normalize_database_url(settings.database_url.get_secret_value())


def run_migrations_offline() -> None:
    """
    Input:
        None.

    Processing:
        1. Resolve the target database URL.
        2. Configure Alembic context in offline SQL-emission mode.
        3. Run migrations inside a transaction.

    Output:
        None: Emits SQL migration statements without connecting to a live database.

    Edge Cases Considered:
        - Uses `literal_binds=True` so generated SQL is standalone.
    """
    url = _resolve_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """
    Input:
        connection (Connection):
            Synchronous SQLAlchemy connection bridged from the async engine.

    Processing:
        1. Bind Alembic context to `connection` and `target_metadata`.
        2. Execute pending migrations within a transaction.

    Output:
        None: Applies schema changes to the connected database.

    Edge Cases Considered:
        - Runs inside Alembic's transactional migration wrapper.
    """
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """
    Input:
        None.

    Processing:
        1. Inject resolved database URL into Alembic config dictionary.
        2. Create a non-pooled async engine.
        3. Run `do_run_migrations` synchronously over the async connection.
        4. Dispose the engine cleanly.

    Output:
        None: Applies migrations asynchronously and closes the engine.

    Edge Cases Considered:
        - Uses `NullPool` so migration scripts never leave dangling connections.
    """
    configuration = config.get_section(config.config_ini_section, {})
    resolved_url = _resolve_database_url()
    configuration["sqlalchemy.url"] = resolved_url
    connect_args = {"statement_cache_size": 0} if "pooler" in resolved_url else {}
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """
    Input:
        None.

    Processing:
        1. Execute `run_async_migrations()` via `asyncio.run()`.

    Output:
        None: Runs online Alembic migrations against the configured database.

    Edge Cases Considered:
        - Matches the async SQLAlchemy 2.x engine used by the FastAPI application.
    """
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
