"""Initialize the database: create tables + seed reference data.

Idempotent — safe to re-run.  Reads DB URL from :class:`shared.config.Config`;
NEVER hardcodes a URL, region, or credential.
"""

from __future__ import annotations


def main() -> int:
    """Create schema (if missing) and seed reference tables.

    Returns
    -------
    int
        ``0`` on success, non-zero on failure (per Unix convention).
    """
    from pathlib import Path

    from shared.config import Config
    from shared.db import get_engine, init_schema, session_scope
    from shared.logging import get_logger, set_correlation_id
    from shared.seed_data import SEED_ALL

    log = get_logger(__name__)
    set_correlation_id()  # fresh UUID4 for this run

    try:
        config = Config()
        engine = get_engine(config)

        # If the DB URL is a relative SQLite path, make sure the parent dir exists.
        db_url = config.db_url
        if db_url.startswith("sqlite:///") and not db_url.startswith("sqlite:////"):
            rel = db_url.replace("sqlite:///", "", 1)
            Path(rel).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)

        # Log the DB target without leaking any creds embedded in postgres URLs.
        log.info("init_db.creating_schema", db_url=db_url.split("@")[-1])
        init_schema(engine)

        with session_scope(config=config) as session:
            counts = SEED_ALL(session)

        # Event calendar (harvest windows, festival/Ramadan demand pulses,
        # historical shocks) — idempotent, same as the reference seeds.
        from shared.seed_events import seed_events

        with session_scope(config=config) as session:
            counts["event_calendar"] = sum(seed_events(session).values())
        log.info("init_db.complete", seeded=counts)
        return 0
    except Exception as exc:  # noqa: BLE001 - top-level script boundary
        log.error("init_db.failed", error=repr(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
