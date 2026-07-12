"""Seed 60 days of synthetic historical cardamom prices.

**DEMO ONLY — not real data.**  Provides enough trailing history for the
forecast engine to produce non-``insufficient_signal`` results during a local
demo run.  Rows are marked ``source_tier=5`` (aggregator/synthetic) and
carry an explicit ``extraction_note`` so nobody mistakes them for genuine
observations.

Determinism: seeded with ``random.Random(42)`` so every run produces the
identical DataFrame.  Idempotent via the store-layer
``(commodity, grade, location, event_date, source_url)`` dedupe key —
running it twice inserts nothing the second time.
"""

from __future__ import annotations

import random
from datetime import UTC, date, datetime, timedelta

# ---------------------------------------------------------------------------
# Named constants — everything a reviewer might tweak lives here.
# ---------------------------------------------------------------------------

_SYNTHETIC_SOURCE_URL: str = "synthetic://demo/seed_synthetic_history.py"
"""Distinct URL prefix so synthetic rows are trivially filtered out."""

_HISTORY_DAYS: int = 60
_SYNTHETIC_LOCATION: str = "siliguri"
_UNIT: str = "INR/kg"
_SYNTHETIC_TIER: int = 5  # honest about synthetic provenance
_RANDOM_SEED: int = 42

# Starting prices and daily upward drift (INR/kg) for each grade — chosen so
# a 60-day series lands in the observed 2000-3000 range at the tail.  We use
# a piecewise pattern: gentle drift for the first ``_STABLE_DAYS`` days, then
# accelerated drift for the trailing ``_SHOCK_DAYS`` — this represents a
# realistic "recent supply shock" and is what the momentum rules are
# calibrated to catch.  Without the shock, a smooth linear trend produces
# tiny MA-deviations and the rules correctly stay stable.
_STABLE_DAYS: int = 45
_SHOCK_DAYS: int = 15  # _STABLE_DAYS + _SHOCK_DAYS must equal _HISTORY_DAYS

_GRADE_CONFIG: dict[str, tuple[float, float, float, float]] = {
    # grade -> (start_price, stable_drift, shock_drift, daily_noise_pct)
    "badadana": (2000.0, 5.0, 25.0, 0.010),
    "chotadana": (1700.0, 4.0, 20.0, 0.010),
}


def _build_synthetic_facts(today: date) -> list[dict]:
    """Return a list of dicts ready to be inserted as PriceFact rows.

    Uses a fixed random seed so successive runs generate identical data.
    Piecewise: gentle drift for ``_STABLE_DAYS`` days, then a steeper "shock"
    drift for the trailing ``_SHOCK_DAYS`` days.  This produces a MA-deviation
    at the tail that reliably crosses the 3%/5% momentum bands.
    """
    assert _STABLE_DAYS + _SHOCK_DAYS == _HISTORY_DAYS, (
        "day partition inconsistent"
    )
    rng = random.Random(_RANDOM_SEED)
    facts: list[dict] = []
    for offset in range(_HISTORY_DAYS, 0, -1):
        event_date = today - timedelta(days=offset)
        days_elapsed = _HISTORY_DAYS - offset  # 0 (oldest) → _HISTORY_DAYS-1 (newest)
        for grade, (start, stable_drift, shock_drift, noise_pct) in _GRADE_CONFIG.items():
            if days_elapsed < _STABLE_DAYS:
                base = start + stable_drift * days_elapsed
            else:
                stable_tail = start + stable_drift * _STABLE_DAYS
                base = stable_tail + shock_drift * (days_elapsed - _STABLE_DAYS)
            noise = rng.gauss(0.0, base * noise_pct)
            price = max(1.0, base + noise)
            facts.append(
                {
                    "commodity": "large_cardamom",
                    "grade": grade,
                    "value_numeric": round(price, 2),
                    "unit": _UNIT,
                    "location": _SYNTHETIC_LOCATION,
                    "event_date": event_date,
                    "source_url": _SYNTHETIC_SOURCE_URL,
                    "source_tier": _SYNTHETIC_TIER,
                    "confidence": "low",
                    "extraction_note": (
                        "DEMO ONLY — synthetic history seeded by "
                        "scripts/seed_synthetic_history.py (seed=42). "
                        "Not real observations."
                    ),
                }
            )
    return facts


def main() -> int:
    """Insert synthetic history rows into ``price_facts``.

    Returns
    -------
    int
        ``0`` on success, non-zero on failure.
    """
    from sqlalchemy import select

    from shared.config import Config
    from shared.db import session_scope
    from shared.logging import get_logger, set_correlation_id
    from shared.models import PriceFact

    log = get_logger(__name__)
    correlation_id = set_correlation_id()
    config = Config()

    today = datetime.now(UTC).date()
    facts = _build_synthetic_facts(today)
    log.info(
        "synthetic_history.start",
        correlation_id=correlation_id,
        count=len(facts),
    )

    try:
        inserted = 0
        skipped = 0
        with session_scope(config=config) as session:
            for fact in facts:
                # Dedupe key mirrors ingestion.store.store_facts.
                existing = session.execute(
                    select(PriceFact.id)
                    .where(PriceFact.commodity == fact["commodity"])
                    .where(PriceFact.grade == fact["grade"])
                    .where(PriceFact.location == fact["location"])
                    .where(PriceFact.event_date == fact["event_date"])
                    .where(PriceFact.source_url == fact["source_url"])
                    .limit(1)
                ).scalar_one_or_none()
                if existing is not None:
                    skipped += 1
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

        log.info("synthetic_history.complete", inserted=inserted, skipped=skipped)
        print(  # noqa: T201 - CLI summary
            f"[synthetic-history] inserted={inserted} skipped={skipped} "
            f"(seed={_RANDOM_SEED}, days={_HISTORY_DAYS})"
        )
        return 0
    except Exception as exc:  # noqa: BLE001
        log.error("synthetic_history.failed", error=repr(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
