"""Shared pytest fixtures for himalayan-arb.

Everything below is opt-in — downstream test files (P2 models, P3 forecast,
P4 parser, P5 integration) can request whichever fixture they need.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from shared.config import Config


# ---------------------------------------------------------------------------
# Environment hygiene
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Strip host env vars that could leak into tests (secrets, DB URLs, AWS).

    Applied automatically to every test.  Tests that need a specific env value
    should ``monkeypatch.setenv(...)`` inside the test body.
    """
    for var in (
        "DB_URL",
        "LOG_LEVEL",
        "ENVIRONMENT",
        "ANTHROPIC_API_KEY",
        "AGMARKNET_API_KEY",
        "SPICES_BOARD_DAILY_URL",
        "AGMARKNET_BASE_URL",
        "KATHMANDU_POST_RSS_URL",
        "KALIMATI_API_URL",
        "HTTP_USER_AGENT",
        "HTTP_TIMEOUT_SECONDS",
        "HTTP_MAX_RETRIES",
        "RATE_LIMIT_PER_DOMAIN_PER_HOUR",
        "AWS_REGION",
        "AWS_DEFAULT_REGION",
        "AWS_PROFILE",
    ):
        monkeypatch.delenv(var, raising=False)


# ---------------------------------------------------------------------------
# Config + DB fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def tmp_db_url(tmp_path: Path) -> str:
    """Return a SQLite URL pointing at a temp-directory database file."""
    db_path = tmp_path / "himalayan-test.db"
    return f"sqlite:///{db_path}"


@pytest.fixture
def test_config(
    tmp_db_url: str, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Config]:
    """Yield a :class:`Config` that points at a fresh tmp SQLite DB.

    Also forces ``environment=local`` so structured logging renders as pretty
    console output (matches developer expectations locally, and prevents JSON
    log spam in test output).
    """
    monkeypatch.setenv("DB_URL", tmp_db_url)
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    # Pydantic-settings reads env at instantiation, not import-time.
    yield Config()


@pytest.fixture
def repo_root() -> Path:
    """Absolute path to the himalayan-arb repo root (parent of ``tests/``)."""
    return Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Shared DB session fixture used by U5 (reconciliation, event calendar,
# backend routes).  Kept in conftest.py so tmp-db creation stays
# consistent across test modules.
# ---------------------------------------------------------------------------


@pytest.fixture
def tmp_db_engine(tmp_path: Path):
    """Return a fresh SQLite engine backed by a temp file, with FKs on.

    The full ORM schema is created via ``Base.metadata.create_all`` so
    tests do not need to run Alembic migrations to exercise queries.
    """
    from sqlalchemy import create_engine, event

    from shared.models import Base

    db_path = tmp_path / "u5_test.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _connection_record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def tmp_db_session(tmp_db_engine):
    """Yield a session bound to a per-test tmp SQLite DB.

    Used by every U5 test (reconciliation agent, event calendar query,
    backend routes) so no test leaks state to another.
    """
    from sqlalchemy.orm import Session, sessionmaker

    factory = sessionmaker(
        bind=tmp_db_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        future=True,
    )
    sess: Session = factory()
    try:
        yield sess
    finally:
        sess.close()
