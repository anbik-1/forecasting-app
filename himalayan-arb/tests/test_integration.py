"""End-to-end integration tests for the MVP-Zero pipeline.

Exercises the full path:
    init_db → ingest (fixture HTML) → seed synthetic history → forecast

Each test runs against a fresh tmp SQLite DB via the ``DB_URL`` env var
(picked up by :class:`shared.config.Config`).  We monkeypatch env, then
build a Config, then explicitly pass it into each helper — this side-steps
the caches inside :mod:`shared.db` that would otherwise pin us to the
default file DB.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path as _Path  # noqa: F401


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def integration_db(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> str:
    """Set DB_URL to a fresh tmp SQLite and dispose caches on teardown."""
    from shared.db import dispose_all_engines

    db_path = tmp_path / "integration.db"
    url = f"sqlite:///{db_path}"
    monkeypatch.setenv("DB_URL", url)
    monkeypatch.setenv("ENVIRONMENT", "local")
    # Ensure any stale cached engine (from a prior test) is dropped.
    dispose_all_engines()
    yield url
    dispose_all_engines()


def _init_db_and_seed(url: str) -> None:
    """Create schema + seed reference data on the given DB URL."""
    from shared.config import Config
    from shared.db import get_engine, init_schema, session_scope
    from shared.seed_data import SEED_ALL

    cfg = Config()
    assert cfg.db_url == url, f"env not honoured: {cfg.db_url!r} != {url!r}"
    engine = get_engine(cfg)
    init_schema(engine)
    with session_scope(config=cfg) as session:
        SEED_ALL(session)


def _seed_synthetic_history(
    url: str, today: date | None = None
) -> int:
    """Insert synthetic history via the demo script's helper.

    Uses the same deterministic construction as
    :mod:`scripts.seed_synthetic_history`.
    """
    from sqlalchemy import select

    from scripts.seed_synthetic_history import _build_synthetic_facts
    from shared.config import Config
    from shared.db import session_scope
    from shared.models import PriceFact

    cfg = Config()
    assert cfg.db_url == url, f"env not honoured: {cfg.db_url!r}"
    facts = _build_synthetic_facts(today or datetime.now(UTC).date())
    inserted = 0
    with session_scope(config=cfg) as session:
        for fact in facts:
            exists = session.execute(
                select(PriceFact.id)
                .where(PriceFact.commodity == fact["commodity"])
                .where(PriceFact.grade == fact["grade"])
                .where(PriceFact.location == fact["location"])
                .where(PriceFact.event_date == fact["event_date"])
                .where(PriceFact.source_url == fact["source_url"])
                .limit(1)
            ).scalar_one_or_none()
            if exists is not None:
                continue
            session.add(
                PriceFact(
                    commodity=fact["commodity"],
                    grade=fact["grade"],
                    value_numeric=fact["value_numeric"],
                    unit=fact["unit"],
                    location=fact["location"],
                    event_date=fact["event_date"],
                    fetch_datetime=datetime.now(UTC),
                    source_url=fact["source_url"],
                    source_tier=fact["source_tier"],
                    confidence=fact["confidence"],
                    extraction_note=fact["extraction_note"],
                )
            )
            inserted += 1
    return inserted


def _ingest_fixture(url: str, repo_root: Path) -> int:
    """Parse the fixture HTML and store facts against the configured DB.

    Returns the number of ingestion_runs rows written (should be exactly 1).
    """
    from sqlalchemy import select

    from ingestion.spices_board import parse_spices_board_html
    from ingestion.store import store_facts
    from shared.config import Config
    from shared.db import session_scope
    from shared.logging import set_correlation_id
    from shared.models import IngestionRun, SourceRegistry
    from shared.seed_data import SPICES_BOARD_SOURCE_NAME

    fixture = repo_root / "tests" / "fixtures" / "spices_board_sample.html"
    html = fixture.read_text(encoding="utf-8")
    cid = set_correlation_id()

    cfg = Config()
    assert cfg.db_url == url

    run_id: int | None = None
    with session_scope(config=cfg) as session:
        source = session.execute(
            select(SourceRegistry).where(
                SourceRegistry.name == SPICES_BOARD_SOURCE_NAME
            )
        ).scalar_one()
        run = IngestionRun(
            source_id=source.id,
            started_at=datetime.now(UTC),
            status="running",
            facts_extracted=0,
            correlation_id=cid,
        )
        session.add(run)
        session.flush()
        run_id = run.id

    facts = parse_spices_board_html(
        html=html,
        source_url=cfg.spices_board_daily_url,
        fetch_dt=datetime.now(UTC),
    )
    with session_scope(config=cfg) as session:
        inserted, _skipped = store_facts(session, facts)
        run = session.get(IngestionRun, run_id)
        assert run is not None
        run.finished_at = datetime.now(UTC)
        run.status = "success"
        run.facts_extracted = inserted
        run.error_message = None
    return run_id  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_full_pipeline_end_to_end(
    integration_db: str, repo_root: Path
) -> None:
    """Init DB → ingest fixture → seed history → run forecast → assert forecast row exists."""
    from sqlalchemy import select

    from scripts.run_forecast import FORECAST_TARGETS
    from scripts.run_forecast import main as forecast_main
    from shared.config import Config
    from shared.db import session_scope
    from shared.models import Forecast

    _init_db_and_seed(integration_db)
    _ingest_fixture(integration_db, repo_root)
    inserted_synth = _seed_synthetic_history(integration_db)
    assert inserted_synth > 0, "synthetic history seeder must insert rows"

    rc = forecast_main()
    assert rc == 0, "forecast orchestrator must exit 0"

    cfg = Config()
    valid_directions = {"up", "down", "stable", "insufficient_signal"}
    with session_scope(config=cfg) as session:
        rows = session.execute(select(Forecast)).scalars().all()
        assert len(rows) == len(FORECAST_TARGETS), (
            f"expected {len(FORECAST_TARGETS)} forecast rows, got {len(rows)}"
        )
        for row in rows:
            assert row.direction.value in valid_directions
            assert isinstance(row.reasoning, str) and row.reasoning
            assert row.model_version.startswith("rules-")
            assert isinstance(row.evidence_fact_ids, list)


def test_ingestion_run_row_recorded(
    integration_db: str, repo_root: Path
) -> None:
    """After a fixture ingest, ingestion_runs has a success row with a UUID cid."""
    import uuid

    from sqlalchemy import select

    from shared.config import Config
    from shared.db import session_scope
    from shared.models import IngestionRun

    _init_db_and_seed(integration_db)
    _ingest_fixture(integration_db, repo_root)

    cfg = Config()
    with session_scope(config=cfg) as session:
        runs = session.execute(select(IngestionRun)).scalars().all()
    assert len(runs) == 1
    run = runs[0]
    assert run.status == "success"
    assert run.facts_extracted > 0
    # correlation_id is a hex UUID (structlog's set_correlation_id uses uuid4().hex).
    cid = run.correlation_id
    assert isinstance(cid, str) and len(cid) in (32, 36)
    # Both hex-32 and dashed-36 forms should parse as UUIDs.
    uuid.UUID(cid)


def test_forecast_row_has_evidence_fact_ids(
    integration_db: str, repo_root: Path
) -> None:
    """Every forecast row cites at least one real price_fact id."""
    from sqlalchemy import select

    from scripts.run_forecast import main as forecast_main
    from shared.config import Config
    from shared.db import session_scope
    from shared.models import Forecast, PriceFact

    _init_db_and_seed(integration_db)
    _ingest_fixture(integration_db, repo_root)
    _seed_synthetic_history(integration_db)
    assert forecast_main() == 0

    cfg = Config()
    with session_scope(config=cfg) as session:
        all_fact_ids = {
            fid for (fid,) in session.execute(select(PriceFact.id)).all()
        }
        forecasts = session.execute(select(Forecast)).scalars().all()
        assert forecasts, "no forecasts persisted"
        for f in forecasts:
            assert isinstance(f.evidence_fact_ids, list)
            assert len(f.evidence_fact_ids) > 0, (
                f"forecast {f.id} has empty evidence"
            )
            for fid in f.evidence_fact_ids:
                assert isinstance(fid, int)
                assert fid in all_fact_ids, (
                    f"evidence id {fid} not in price_facts"
                )


def test_dashboard_imports_without_error() -> None:
    """Importing the dashboard module must not execute Streamlit UI."""
    import importlib
    import sys

    # Force a fresh import so we exercise module-level code once.
    sys.modules.pop("dashboard.app", None)
    module = importlib.import_module("dashboard.app")
    # Public entrypoint should exist and be callable.
    assert callable(getattr(module, "main", None))


def test_forecast_produces_non_insufficient_signal_with_history(
    integration_db: str, repo_root: Path
) -> None:
    """With 60d synthetic history + fresh Tier-1 facts, at least one target lands directional."""
    from sqlalchemy import select

    from scripts.run_forecast import main as forecast_main
    from shared.config import Config
    from shared.db import session_scope
    from shared.models import Forecast

    _init_db_and_seed(integration_db)
    _ingest_fixture(integration_db, repo_root)
    _seed_synthetic_history(integration_db)
    assert forecast_main() == 0

    cfg = Config()
    with session_scope(config=cfg) as session:
        directions = [
            r.direction.value
            for r in session.execute(select(Forecast)).scalars().all()
        ]
    # With a rising synthetic trend, at least one of the four targets should
    # come back non-``insufficient_signal``. If all four were
    # insufficient_signal, the pipeline is not actually exercising the rules.
    assert any(d != "insufficient_signal" for d in directions), (
        f"all forecasts were insufficient_signal: {directions}"
    )
