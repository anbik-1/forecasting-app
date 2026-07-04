"""Run the rules-based forecast for every configured MVP-Zero target.

For each ``(commodity, grade, horizon)`` triple:

1. Query the ``price_facts`` slice from the DB via pandas.
2. Feed it to :func:`forecast.engine.forecast_price` (Layer A + Layer C).
3. Persist a :class:`shared.models.Forecast` row.

Prints a compact one-line summary per forecast to stdout.

All configuration flows through :class:`shared.config.Config`.
"""

from __future__ import annotations

from datetime import UTC, datetime

# ---------------------------------------------------------------------------
# MVP-Zero targets: cardamom only, two grades, two horizons.
# ---------------------------------------------------------------------------

FORECAST_TARGETS: tuple[tuple[str, str, str], ...] = (
    ("large_cardamom", "badadana", "1w"),
    ("large_cardamom", "badadana", "2w"),
    ("large_cardamom", "chotadana", "1w"),
    ("large_cardamom", "chotadana", "2w"),
)

# Columns the forecast engine requires — same list as forecast.engine.REQUIRED_COLUMNS.
_FACT_COLUMNS: str = (
    "id, commodity, grade, value_numeric, unit, location, "
    "event_date, fetch_datetime, source_tier, confidence"
)


def _load_facts_df(config):  # noqa: ANN001
    """Load ``price_facts`` into a pandas DataFrame with primitive columns.

    We use a raw ``read_sql_query`` (rather than the ORM) so enum columns
    come back as their underlying string values — which is exactly what the
    forecast engine expects.
    """
    import pandas as pd

    from shared.db import get_engine

    engine = get_engine(config)
    query = (
        f"SELECT {_FACT_COLUMNS} FROM price_facts "
        "WHERE superseded_by_id IS NULL"
    )
    df = pd.read_sql_query(query, engine)
    if not df.empty:
        # Ensure engine-friendly dtypes.
        df["value_numeric"] = df["value_numeric"].astype(float)
        df["source_tier"] = df["source_tier"].astype(int)
        df["event_date"] = pd.to_datetime(df["event_date"]).dt.date
        df["fetch_datetime"] = pd.to_datetime(df["fetch_datetime"])
    return df


def main() -> int:
    """Run every configured forecast and persist the results.

    Returns
    -------
    int
        ``0`` on success (all targets processed, even if some returned
        ``insufficient_signal``), non-zero if the whole run failed.
    """
    from forecast.engine import forecast_price
    from shared.config import Config
    from shared.db import session_scope
    from shared.exceptions import ForecastError
    from shared.logging import get_logger, set_correlation_id
    from shared.models import Forecast

    log = get_logger(__name__)
    correlation_id = set_correlation_id()
    config = Config()
    now = datetime.now(UTC)

    log.info(
        "forecast.start",
        correlation_id=correlation_id,
        targets=len(FORECAST_TARGETS),
    )

    try:
        facts_df = _load_facts_df(config)
    except Exception as exc:  # noqa: BLE001
        log.error("forecast.load_facts_failed", error=repr(exc))
        return 1

    if facts_df.empty:
        log.warning("forecast.no_facts")
        print("[forecast] no price_facts rows in DB — nothing to forecast")  # noqa: T201
        return 0

    log.info("forecast.facts_loaded", rows=len(facts_df))

    summaries: list[str] = []
    persisted = 0
    errors = 0

    for commodity, grade, horizon in FORECAST_TARGETS:
        try:
            result = forecast_price(
                facts_df=facts_df,
                commodity=commodity,
                grade=grade,
                horizon=horizon,
                now=now,
            )
        except ForecastError as exc:
            errors += 1
            log.warning(
                "forecast.target_failed",
                commodity=commodity,
                grade=grade,
                horizon=horizon,
                error=str(exc),
            )
            summaries.append(
                f"  {commodity}/{grade}/{horizon}: SKIPPED ({exc.message})"
            )
            continue

        # Persist a Forecast row.
        try:
            with session_scope(config=config) as session:
                session.add(
                    Forecast(
                        commodity=result.commodity,
                        grade=result.grade,
                        horizon=result.horizon,
                        direction=result.direction,
                        magnitude_band=result.magnitude_band,
                        confidence=result.confidence,
                        reasoning=result.reasoning,
                        evidence_fact_ids=list(result.evidence_fact_ids),
                        generated_at=result.generated_at,
                        staleness_flag=result.staleness_flag,
                        human_reviewed=False,
                        model_version=result.model_version,
                    )
                )
            persisted += 1
        except Exception as exc:  # noqa: BLE001
            errors += 1
            log.error(
                "forecast.persist_failed",
                commodity=commodity,
                grade=grade,
                horizon=horizon,
                error=repr(exc),
            )
            summaries.append(
                f"  {commodity}/{grade}/{horizon}: PERSIST FAILED ({exc!r})"
            )
            continue

        mag = result.magnitude_band or "-"
        summaries.append(
            f"  {commodity}/{grade}/{horizon}: "
            f"direction={result.direction} magnitude={mag} "
            f"confidence={result.confidence} "
            f"stale={result.staleness_flag} "
            f"evidence_facts={len(result.evidence_fact_ids)}"
        )

    print("[forecast] summary:")  # noqa: T201
    for line in summaries:
        print(line)  # noqa: T201
    print(  # noqa: T201
        f"[forecast] persisted={persisted} errors={errors} "
        f"correlation_id={correlation_id}"
    )
    log.info(
        "forecast.complete",
        persisted=persisted,
        errors=errors,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
