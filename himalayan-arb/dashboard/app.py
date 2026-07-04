"""Streamlit dashboard for himalayan-arb MVP-Zero.

Three tabs:
    1. Latest Forecasts — one row per (commodity, grade, horizon).
    2. Price History — line chart + underlying facts table.
    3. Raw Facts (Recent) — filterable table of recent price_facts.

Sidebar shows system status: DB reachability, last ingestion time, total
facts count.

All queries are wrapped in :func:`st.cache_data` (5 min TTL) so navigating
between tabs does not hammer the DB.

All configuration flows through :class:`shared.config.Config`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd
import streamlit as st

from shared.config import Config
from shared.db import get_engine

# ---------------------------------------------------------------------------
# Page-level constants
# ---------------------------------------------------------------------------

_PAGE_TITLE: str = "himalayan-arb — MVP-Zero"
_BANNER: str = (
    "**MVP-Zero:** cardamom-only, Spices Board only, rules-based forecast. "
    "Not for automated trading."
)
_CACHE_TTL_SECONDS: int = 300  # 5 minutes
_FACTS_RECENT_LIMIT: int = 200

_DIRECTION_ARROW: dict[str, str] = {
    "up": "🟢 ↑",
    "down": "🔴 ↓",
    "stable": "⚪ →",
    "insufficient_signal": "⚫ ∅",
}
_CONFIDENCE_BADGE: dict[str, str] = {
    "high": "🟢 high",
    "medium": "🟡 medium",
    "low": "🔴 low",
}


# ---------------------------------------------------------------------------
# Cached data-loaders (per-session Config so caching works cleanly)
# ---------------------------------------------------------------------------


@st.cache_resource
def _config() -> Config:
    return Config()


def _engine():
    return get_engine(_config())


@st.cache_data(ttl=_CACHE_TTL_SECONDS)
def load_latest_forecasts() -> pd.DataFrame:
    """Latest forecast row per (commodity, grade, horizon)."""
    query = """
        SELECT f.commodity, f.grade, f.horizon, f.direction, f.magnitude_band,
               f.confidence, f.generated_at, f.staleness_flag, f.reasoning,
               f.evidence_fact_ids, f.model_version
        FROM forecasts f
        JOIN (
            SELECT commodity, grade, horizon, MAX(generated_at) AS latest
            FROM forecasts
            GROUP BY commodity, grade, horizon
        ) latest_pick
        ON f.commodity = latest_pick.commodity
        AND f.grade = latest_pick.grade
        AND f.horizon = latest_pick.horizon
        AND f.generated_at = latest_pick.latest
        ORDER BY f.commodity, f.grade, f.horizon
    """
    return pd.read_sql_query(query, _engine())


@st.cache_data(ttl=_CACHE_TTL_SECONDS)
def load_price_history(commodity: str, grade: str) -> pd.DataFrame:
    """Fact rows for a specific (commodity, grade), oldest first."""
    query = """
        SELECT id, commodity, grade, value_numeric, unit, location,
               event_date, fetch_datetime, source_url, source_tier, confidence
        FROM price_facts
        WHERE commodity = :commodity
          AND grade = :grade
          AND superseded_by_id IS NULL
        ORDER BY event_date ASC, id ASC
    """
    df = pd.read_sql_query(
        query, _engine(), params={"commodity": commodity, "grade": grade}
    )
    if not df.empty:
        df["event_date"] = pd.to_datetime(df["event_date"])
        df["value_numeric"] = df["value_numeric"].astype(float)
    return df


@st.cache_data(ttl=_CACHE_TTL_SECONDS)
def load_recent_facts(limit: int) -> pd.DataFrame:
    """Most-recent ``limit`` price_facts rows (by event_date desc, id desc)."""
    query = f"""
        SELECT id, commodity, grade, value_numeric, unit, location,
               event_date, fetch_datetime, source_url, source_tier, confidence,
               extraction_note
        FROM price_facts
        WHERE superseded_by_id IS NULL
        ORDER BY event_date DESC, id DESC
        LIMIT {int(limit)}
    """
    return pd.read_sql_query(query, _engine())


@st.cache_data(ttl=_CACHE_TTL_SECONDS)
def load_system_status() -> dict[str, Any]:
    """Sidebar system-status blob."""
    status: dict[str, Any] = {"db_connected": False, "error": None}
    try:
        engine = _engine()
        with engine.connect() as conn:
            facts_count = (
                conn.exec_driver_sql("SELECT COUNT(*) FROM price_facts")
                .scalar_one()
            )
            forecasts_count = (
                conn.exec_driver_sql("SELECT COUNT(*) FROM forecasts")
                .scalar_one()
            )
            last_run = (
                conn.exec_driver_sql(
                    "SELECT MAX(finished_at) FROM ingestion_runs WHERE status = 'success'"
                ).scalar_one()
            )
        status.update(
            db_connected=True,
            facts_count=int(facts_count),
            forecasts_count=int(forecasts_count),
            last_ingestion_at=last_run,
        )
    except Exception as exc:  # noqa: BLE001 - surface to sidebar only
        status["error"] = repr(exc)
    return status


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------


def _fmt_direction(direction: str) -> str:
    return _DIRECTION_ARROW.get(direction, direction)


def _fmt_confidence(confidence: str) -> str:
    return _CONFIDENCE_BADGE.get(confidence, confidence)


def _fmt_staleness(flag: Any) -> str:
    return "⚠️ stale" if bool(flag) else "✓ fresh"


def _render_sidebar() -> None:
    st.sidebar.header("System status")
    status = load_system_status()
    if not status["db_connected"]:
        st.sidebar.error(f"DB unreachable: {status.get('error')}")
        return
    st.sidebar.success("DB connected ✓")
    st.sidebar.metric("Facts (active)", status.get("facts_count", 0))
    st.sidebar.metric("Forecasts", status.get("forecasts_count", 0))
    last_run = status.get("last_ingestion_at")
    if last_run is None:
        st.sidebar.info("No successful ingestion yet.")
    else:
        # Normalise to ISO-ish string for display without exploding on Postgres/SQLite diffs.
        try:
            if isinstance(last_run, str):
                last_run_dt = datetime.fromisoformat(last_run.replace("Z", "+00:00"))
            else:
                last_run_dt = last_run
            st.sidebar.write(f"**Last ingestion:** {last_run_dt}")
        except Exception:  # noqa: BLE001
            st.sidebar.write(f"**Last ingestion:** {last_run!s}")
    st.sidebar.caption("Cache TTL: 5 minutes. Refresh page to force reload.")


def _render_latest_forecasts_tab() -> None:
    st.subheader("Latest Forecasts")
    df = load_latest_forecasts()
    if df.empty:
        st.info(
            "No forecasts yet. Run `make ingest && make forecast` "
            "(or use the fixture-based demo scripts) to populate."
        )
        return

    display = df.copy()
    display["direction"] = display["direction"].apply(_fmt_direction)
    display["confidence"] = display["confidence"].apply(_fmt_confidence)
    display["staleness"] = display["staleness_flag"].apply(_fmt_staleness)
    display["magnitude"] = display["magnitude_band"].fillna("-")

    st.dataframe(
        display[
            [
                "commodity",
                "grade",
                "horizon",
                "direction",
                "magnitude",
                "confidence",
                "staleness",
                "generated_at",
                "model_version",
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )

    st.markdown("---")
    st.markdown("**Reasoning (expandable):**")
    for _, row in df.iterrows():
        label = (
            f"{row['commodity']} / {row['grade']} / {row['horizon']} — "
            f"{_fmt_direction(row['direction'])} "
            f"[{_fmt_confidence(row['confidence'])}]"
        )
        with st.expander(label):
            st.write(row["reasoning"])
            evidence = row.get("evidence_fact_ids")
            if evidence is not None:
                st.caption(f"Evidence fact ids: {evidence}")


def _render_price_history_tab() -> None:
    st.subheader("Price History")
    # Discover available (commodity, grade) pairs from the facts table.
    pairs_df = pd.read_sql_query(
        "SELECT DISTINCT commodity, grade FROM price_facts "
        "WHERE superseded_by_id IS NULL "
        "ORDER BY commodity, grade",
        _engine(),
    )
    if pairs_df.empty:
        st.info("No price facts yet — ingestion has not run.")
        return

    commodities = sorted(pairs_df["commodity"].unique().tolist())
    commodity = st.selectbox("Commodity", commodities)
    grades = sorted(
        pairs_df[pairs_df["commodity"] == commodity]["grade"].unique().tolist()
    )
    grade = st.selectbox("Grade", grades)

    df = load_price_history(commodity, grade)
    if df.empty:
        st.info("No history for this commodity/grade combination.")
        return

    chart_df = df.set_index("event_date")[["value_numeric"]].rename(
        columns={"value_numeric": f"{commodity}/{grade} price"}
    )
    st.line_chart(chart_df)

    st.markdown("**Underlying facts (most recent 200):**")
    show = df.tail(200).copy()
    # Streamlit renders http/https URLs as clickable in st.dataframe.
    st.dataframe(
        show,
        use_container_width=True,
        hide_index=True,
        column_config={
            "source_url": st.column_config.LinkColumn("source_url"),
        },
    )


def _render_raw_facts_tab() -> None:
    st.subheader(f"Raw Facts (most recent {_FACTS_RECENT_LIMIT})")
    df = load_recent_facts(_FACTS_RECENT_LIMIT)
    if df.empty:
        st.info("No price facts yet.")
        return

    with st.expander("Filters", expanded=True):
        col1, col2, col3 = st.columns(3)
        commodities = sorted(df["commodity"].unique().tolist())
        grades = sorted(df["grade"].unique().tolist())
        tiers = sorted(df["source_tier"].unique().tolist())

        selected_commodities = col1.multiselect(
            "Commodity", commodities, default=commodities
        )
        selected_grades = col2.multiselect("Grade", grades, default=grades)
        selected_tiers = col3.multiselect(
            "Source tier", tiers, default=tiers
        )
        min_date = pd.to_datetime(df["event_date"]).min()
        max_date = pd.to_datetime(df["event_date"]).max()
        date_range = st.date_input(
            "Event date range",
            value=(min_date.date(), max_date.date()),
            min_value=min_date.date(),
            max_value=max_date.date(),
        )

    filtered = df[
        df["commodity"].isin(selected_commodities)
        & df["grade"].isin(selected_grades)
        & df["source_tier"].isin(selected_tiers)
    ].copy()
    if isinstance(date_range, tuple) and len(date_range) == 2:
        start_d, end_d = date_range
        filtered = filtered[
            (pd.to_datetime(filtered["event_date"]).dt.date >= start_d)
            & (pd.to_datetime(filtered["event_date"]).dt.date <= end_d)
        ]

    st.caption(f"Showing {len(filtered)} of {len(df)} rows.")
    st.dataframe(
        filtered,
        use_container_width=True,
        hide_index=True,
        column_config={
            "source_url": st.column_config.LinkColumn("source_url"),
        },
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:  # pragma: no cover - Streamlit entrypoint, not unit-tested
    """Streamlit script entrypoint (invoked via ``streamlit run``)."""
    st.set_page_config(page_title=_PAGE_TITLE, layout="wide")
    st.title(_PAGE_TITLE)
    st.info(_BANNER)
    _render_sidebar()

    tab_latest, tab_history, tab_raw = st.tabs(
        ["Latest Forecasts", "Price History", "Raw Facts (Recent)"]
    )
    with tab_latest:
        _render_latest_forecasts_tab()
    with tab_history:
        _render_price_history_tab()
    with tab_raw:
        _render_raw_facts_tab()


# Streamlit convention: script executes at import-time on `streamlit run`.
# We guard with `if __name__ == '__main__'` so importing the module (for the
# smoke test) does NOT trigger UI rendering (which would spew warnings).
if __name__ == "__main__":  # pragma: no cover
    main()
