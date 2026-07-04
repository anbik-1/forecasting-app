"""FastAPI application factory for himalayan-arb backend."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from shared.config import Config
from shared.db import get_engine, get_session_factory


SessionMaker = Callable[[], "Iterator[Session]"]


def _default_session_dep(config: Config) -> SessionMaker:
    """Return a FastAPI-compatible session-yielding dependency."""
    engine = get_engine(config)
    factory = get_session_factory(engine)

    def _dep() -> Iterator[Session]:
        session = factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    return _dep


def create_app(
    config: Config | None = None,
    session_dependency: SessionMaker | None = None,
) -> FastAPI:
    """Build a fresh :class:`FastAPI` app.

    Parameters
    ----------
    config:
        Optional pre-built config; defaults to ``Config()``.
    session_dependency:
        Optional override for the session-yielding dependency.  Tests pass
        a custom one that yields a session bound to an in-memory SQLite.

    Returns
    -------
    FastAPI
        Configured app with every route registered.
    """
    cfg = config or Config()
    dep = session_dependency or _default_session_dep(cfg)

    # Local imports keep create_app fast and avoid a circular import.
    from backend.routes import backtest, conflicts, events, forecasts

    app = FastAPI(
        title="himalayan-arb backend",
        version="0.1.0",
        docs_url="/docs",
    )

    # Permissive CORS for the MVP-Zero Streamlit dashboard.  Tighten
    # via configuration before production.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    # Attach the session dependency once so route modules can pull it.
    app.state.session_dependency = dep
    app.state.config = cfg

    app.include_router(forecasts.build_router(dep, cfg))
    app.include_router(conflicts.build_router(dep, cfg))
    app.include_router(events.build_router(dep, cfg))
    app.include_router(backtest.build_router(dep, cfg))

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


__all__ = ["create_app", "SessionMaker"]


# Silence unused-import when the file is imported for its side effects only.
_ = contextmanager
