"""Session dependency for FastAPI routes.

Routes take a session via ``Depends(get_db)``.  Tests override this with
``app.dependency_overrides[get_db] = ...`` to inject a per-test tmp
SQLite session, so no production DB config is ever hit during unit
tests.

The default implementation delegates to :func:`shared.db.session_scope`,
which:

* Reads the DB URL from :class:`shared.config.Config`.
* Commits on clean exit, rolls back on exception.
* Closes the session in ``finally``.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy.orm import Session

from shared.db import session_scope


def get_db() -> Iterator[Session]:
    """Yield a request-scoped SQLAlchemy session.

    Overridable by tests via ``app.dependency_overrides[get_db]``.
    """
    with session_scope() as session:
        yield session


__all__ = ["get_db"]
