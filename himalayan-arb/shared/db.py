"""Database engine and session lifecycle for himalayan-arb.

Downstream code obtains a SQLAlchemy engine via :func:`get_engine`, a session
factory via :func:`get_session_factory`, and per-request sessions via the
:func:`session_scope` context manager.  There is no global session — every
caller must acquire and close its own session (commit-on-exit,
rollback-on-exception).

Connection URL discipline (per D-14, no hardcoded values)
---------------------------------------------------------
The URL comes from :class:`shared.config.Config` — specifically ``db_url``.
Callers may pass a pre-built ``Config`` instance for testing; otherwise the
default constructor reads ``.env`` and process env.  No branch of this module
ever hardcodes a URL, host, or credential.

SQLite vs Postgres
------------------
* **SQLite:** we pass ``connect_args={'check_same_thread': False}`` because
  Streamlit and pytest may share the connection across threads.
* **Postgres:** we enable ``pool_pre_ping=True`` so stale connections behind
  ELBs / pgBouncers are transparently reaped.

Engines are cached per URL — repeat calls to :func:`get_engine` with the same
effective URL return the same :class:`~sqlalchemy.engine.Engine`.  This keeps
tests fast and keeps connection pools sane.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from shared.models import Base

if TYPE_CHECKING:  # pragma: no cover
    from shared.config import Config


# Module-level engine cache: {db_url -> Engine}.  Guarded by a lock because
# Streamlit spawns worker threads and tests may run in parallel.
_engine_cache: dict[str, Engine] = {}
_engine_cache_lock = threading.Lock()

# Session factory cache: {id(engine) -> sessionmaker}.
_sessionmaker_cache: dict[int, sessionmaker[Session]] = {}
_sessionmaker_cache_lock = threading.Lock()


def _load_config() -> "Config":
    """Import and instantiate :class:`shared.config.Config` lazily.

    Deferred so this module is importable even if the ``shared.config``
    subtree isn't fully wired up yet (e.g. during early parallel scaffolding).
    """
    from shared.config import Config  # local import to avoid circular deps

    return Config()


def _build_engine(db_url: str) -> Engine:
    """Build a fresh :class:`Engine` for ``db_url`` with dialect-appropriate opts."""
    if db_url.startswith("sqlite"):
        # ``check_same_thread=False`` is required because Streamlit and
        # pytest-xdist share the connection across threads.  SQLite's
        # thread-safety warning does not apply to short, serialized ops.
        return create_engine(
            db_url,
            connect_args={"check_same_thread": False},
            future=True,
        )

    # Postgres (or any non-SQLite dialect): enable pre-ping so we survive
    # pgBouncer / ELB idle-connection reaping.
    return create_engine(
        db_url,
        pool_pre_ping=True,
        pool_recycle=1800,  # 30 minutes; conservative default
        future=True,
    )


def get_engine(config: "Config | None" = None) -> Engine:
    """Return a cached :class:`Engine` for ``config.db_url``.

    Parameters
    ----------
    config:
        Optional pre-built :class:`shared.config.Config`.  If omitted, one is
        constructed from environment + ``.env``.

    Returns
    -------
    Engine
        Cached engine bound to the resolved DB URL.

    Notes
    -----
    Engines are cached per URL, not per config object — two ``Config``
    instances with the same URL share an engine (and thus a connection pool).
    """
    cfg = config if config is not None else _load_config()
    db_url = cfg.db_url

    with _engine_cache_lock:
        engine = _engine_cache.get(db_url)
        if engine is None:
            engine = _build_engine(db_url)
            _engine_cache[db_url] = engine
        return engine


def get_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a cached :class:`sessionmaker` bound to ``engine``.

    Sessions produced by the factory have ``expire_on_commit=False`` so that
    ORM instances remain usable after ``session.commit()`` — a nicer default
    for our short-lived request/task scopes.
    """
    key = id(engine)
    with _sessionmaker_cache_lock:
        factory = _sessionmaker_cache.get(key)
        if factory is None:
            factory = sessionmaker(
                bind=engine,
                autoflush=False,
                autocommit=False,
                expire_on_commit=False,
                future=True,
            )
            _sessionmaker_cache[key] = factory
        return factory


@contextmanager
def session_scope(
    config: "Config | None" = None,
    engine: Engine | None = None,
) -> Iterator[Session]:
    """Context manager yielding a session with commit / rollback semantics.

    Usage
    -----
    ::

        with session_scope() as session:
            session.add(PriceFact(...))
            # commit happens automatically on clean exit
            # rollback happens automatically on exception

    Parameters
    ----------
    config:
        Optional :class:`Config`.  Ignored if ``engine`` is passed.
    engine:
        Optional pre-built engine (for tests using an in-memory SQLite).

    Yields
    ------
    Session
        An open SQLAlchemy session.
    """
    eng = engine if engine is not None else get_engine(config)
    factory = get_session_factory(eng)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_schema(engine: Engine) -> None:
    """Create every table on ``engine`` via ``Base.metadata.create_all``.

    Intended for local SQLite development and unit-test setup only.
    Production deployments run Alembic migrations (see ``migrations/``).
    """
    Base.metadata.create_all(engine)


def dispose_all_engines() -> None:
    """Dispose every cached engine and clear the caches.

    Primarily useful for test teardown to avoid stale connections leaking
    across test modules.
    """
    with _engine_cache_lock:
        for eng in _engine_cache.values():
            eng.dispose()
        _engine_cache.clear()
    with _sessionmaker_cache_lock:
        _sessionmaker_cache.clear()


__all__ = [
    "get_engine",
    "get_session_factory",
    "session_scope",
    "init_schema",
    "dispose_all_engines",
]
