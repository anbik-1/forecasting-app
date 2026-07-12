"""HTTP backend for himalayan-arb.

Thin FastAPI app that exposes dashboard actions (mark-forecast-reviewed,
resolve-conflict, approve-event, run-backtest) so the Streamlit dashboard
can POST to them.

The app is built via :func:`create_app`.  Callers that need to inject a
custom DB session factory (tests, in-process wiring) pass a
``session_factory`` — otherwise the default resolves from
:class:`shared.config.Config`.
"""

from backend.app import create_app

__all__ = ["create_app"]
