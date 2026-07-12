"""Structured logging for himalayan-arb.

Wraps ``structlog`` so every module can call ``get_logger(__name__)`` and get
a bound logger that:

* emits pretty console output when ``environment == 'local'``, JSON otherwise;
* respects the ``log_level`` from :class:`shared.config.Config`;
* automatically injects the current ``correlation_id`` (a contextvar), so
  requests / ingestion runs / forecast runs can be traced end-to-end.

Typical usage::

    from shared.logging import get_logger, set_correlation_id

    log = get_logger(__name__)
    set_correlation_id("ingest-2026-07-04-abc123")
    log.info("fetched_page", url=url, bytes=len(body))
"""

from __future__ import annotations

import logging
import sys
import uuid
from contextvars import ContextVar

import structlog

from shared.config import Config

# ---------------------------------------------------------------------------
# Correlation ID plumbing
# ---------------------------------------------------------------------------

_correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def set_correlation_id(cid: str | None = None) -> str:
    """Set the current correlation id for logs emitted in this context.

    Parameters
    ----------
    cid:
        Explicit correlation id, or ``None`` to auto-generate a UUID4.

    Returns
    -------
    str
        The correlation id that was set.
    """
    value = cid or uuid.uuid4().hex
    _correlation_id_var.set(value)
    return value


def get_correlation_id() -> str | None:
    """Return the currently-bound correlation id (or ``None`` if unset)."""
    return _correlation_id_var.get()


def _inject_correlation_id(
    logger: logging.Logger, method_name: str, event_dict: dict
) -> dict:
    """structlog processor that stamps the current correlation id on every event."""
    cid = _correlation_id_var.get()
    if cid is not None:
        event_dict.setdefault("correlation_id", cid)
    return event_dict


# ---------------------------------------------------------------------------
# One-shot configuration
# ---------------------------------------------------------------------------

_configured: bool = False


def configure_logging(config: Config | None = None) -> None:
    """Configure structlog + stdlib logging once for the whole process.

    Safe to call multiple times; subsequent calls are no-ops.
    """
    global _configured
    if _configured:
        return

    cfg = config or Config()
    level_name = cfg.log_level.upper()
    level = getattr(logging, level_name, logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=level,
    )

    shared_processors: list = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _inject_correlation_id,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    if cfg.environment == "local":
        renderer: structlog.types.Processor = structlog.dev.ConsoleRenderer(
            colors=sys.stdout.isatty()
        )
    else:
        renderer = structlog.processors.JSONRenderer()

    structlog.configure(
        processors=[*shared_processors, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )

    _configured = True


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a structlog logger bound to ``name`` (lazy-configuring on first call)."""
    if not _configured:
        configure_logging()
    return structlog.get_logger(name)


__all__ = [
    "configure_logging",
    "get_logger",
    "set_correlation_id",
    "get_correlation_id",
]
