"""Alembic environment for himalayan-arb.

Resolves the SQLAlchemy URL dynamically from :class:`shared.config.Config`
so that no DB URL is ever hardcoded in the migration tree (per D-14).

Supports both offline (``alembic upgrade --sql``) and online modes.
Target metadata is :attr:`shared.models.Base.metadata`, which means
``alembic revision --autogenerate`` will pick up every ORM model defined in
``shared/models.py``.
"""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# ---------------------------------------------------------------------------
# Path setup — make ``shared`` importable when Alembic runs from anywhere.
# ---------------------------------------------------------------------------
# migrations/env.py -> migrations/ -> project root
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from shared.config import Config  # noqa: E402  (must follow sys.path tweak)
from shared.models import Base  # noqa: E402


# ---------------------------------------------------------------------------
# Alembic Config object — set the URL dynamically.
# ---------------------------------------------------------------------------
config = context.config

# Interpret alembic.ini's logging config, if present.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _resolve_db_url() -> str:
    """Resolve the DB URL, preferring an explicit ``-x db_url=...`` override.

    Order of precedence:
        1. ``alembic -x db_url=...`` command-line override.
        2. :attr:`shared.config.Config.db_url` (which reads .env / env vars).
    """
    x_args = context.get_x_argument(as_dictionary=True)
    if "db_url" in x_args and x_args["db_url"]:
        return x_args["db_url"]
    # Also honour the standard ALEMBIC_DB_URL env var if set (test convenience).
    env_override = os.environ.get("ALEMBIC_DB_URL")
    if env_override:
        return env_override
    return Config().db_url


config.set_main_option("sqlalchemy.url", _resolve_db_url())

# Metadata every autogenerate + create_all uses.
target_metadata = Base.metadata


# ---------------------------------------------------------------------------
# Migration runners
# ---------------------------------------------------------------------------


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode — emit SQL to stdout, no DB connection.

    Called by ``alembic upgrade head --sql``.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=url.startswith("sqlite"),
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode — open a live connection to the DB."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        future=True,
    )

    with connectable.connect() as connection:
        # ``render_as_batch`` is required for SQLite ALTER TABLE support;
        # harmless on Postgres.
        is_sqlite = connection.dialect.name == "sqlite"
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=is_sqlite,
            compare_type=True,
            compare_server_default=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
