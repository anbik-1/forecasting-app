"""Streamlit dashboard for himalayan-arb (Dashboard v2 / U9).

Six tabs (expanded from the MVP-Zero 3-tab layout):

1. Latest Forecasts  — filter + colored confidence badges + human review action
2. Price History     — chart with event-calendar overlays + zoom + conflict markers
3. Raw Facts         — unchanged (existing filterable table)
4. Conflicts Inbox   — unresolved conflicts, resolve action
5. Event Calendar    — draft / active / expired events, approve + expire
6. Backtest Report   — latest backtest run summary + trigger new run

Sidebar carries system status, LLM cost for the month, alert count, MVP-status
badge.

All backend mutations flow through :mod:`backend.routes` via the FastAPI
``TestClient`` we hold in-process, so the dashboard does not need a separate
uvicorn process for the Streamlit dev flow.  In production a real HTTP call
would replace this — the surface is identical.

All configuration flows through :class:`shared.config.Config`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from shared.config import Config
from shared.db import get_engine

# ---------------------------------------------------------------------------
# Page-level constants
# ---------------------------------------------------------------------------

_PAGE_TITLE: str = "himalayan-arb — Dashboard v2"
_BANNER: str = (
    "**himalayan-arb dashboard v2** — cardamom + ginger + broom-grass, "
    "rules + LLM forecast, human-in-the-loop reviews. Not for automated trading."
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
_EVENT_COLOURS: dict[str, str] = {
    "harvest_start": "rgba(76, 175, 80, 0.25)",
    "harvest_end": "rgba(120, 144, 156, 0.25)",
    "festival_demand": "rgba(255, 152, 0, 0.25)",
    "wedding_season": "rgba(233, 30, 99, 0.20)",
    "quarantine_event": "rgba(211, 47, 47, 0.25)",
    "dgft_notice": "rgba(103, 58, 183, 0.25)",
    "weather_anomaly": "rgba(3, 169, 244, 0.25)",
    "border_closure": "rgba(158, 158, 158, 0.25)",
    "other": "rgba(96, 125, 139, 0.20)",
}
_ZOOM_CHOICES: dict[str, int | None] = {
    "7d": 7,
    "30d": 30,
    "90d": 90,
    "1y": 365,
    "all": None,
}


# ---------------------------------------------------------------------------
# Config + engine helpers
# ---------------------------------------------------------------------------


@st.cache_resource
def _config() -> Config:
    return Config()


def _engine():
    return get_engine(_config())


@st.cache_resource
def _test_client():
    """Return a FastAPI TestClient wrapping the backend app.

    In production the dashboard would talk to an HTTP endpoint; for local
    dev we keep everything in-process so ``streamlit run dashboard/app.py``
    is a single command.
    """
    from fastapi.testclient import TestClient

    from backend.app import create_app

    return TestClient(create_app(config=_config()))


# ---------------------------------------------------------------------------
# Cached data loaders
# ---------------------------------------------------------------------------


@st.cache_data(ttl=_CACHE_TTL_SECONDS)
def load_latest_forecasts() -> pd.DataFrame:
    query = """
        SELECT f.id, f.commodity, f.grade, f.horizon, f.direction, f.magnitude_band,
               f.confidence, f.generated_at, f.staleness_flag, f.reasoning,
               f.evidence_fact_ids, f.model_version, f.human_reviewed,
               f.human_reviewer_note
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
def load_active_events(commodity: str | None = None) -> pd.DataFrame:
    query = """
        SELECT id, event_type, commodity_scope, region_scope, name, description,
               active_start, active_end, recurrence, status, source_reference
        FROM event_calendar
        WHERE status IN ('draft','active')
        ORDER BY active_start DESC
        LIMIT 500
    """
    df = pd.read_sql_query(query, _engine())
    if commodity and not df.empty:
        df = df[df["commodity_scope"].astype(str).str.contains(commodity, na=False)]
    if not df.empty:
        df["active_start"] = pd.to_datetime(df["active_start"])
        df["active_end"] = pd.to_datetime(df["active_end"])
    return df


@st.cache_data(ttl=_CACHE_TTL_SECONDS)
def load_unresolved_conflicts(
    commodity: str | None = None,
    category: str | None = None,
) -> pd.DataFrame:
    query = """
        SELECT id, commodity, grade, fact_ids, timeframe_start, timeframe_end,
               description, reasoning, categorized_as, resolved, created_at
        FROM conflicts
        WHERE resolved = 0 OR resolved = FALSE
        ORDER BY created_at DESC
        LIMIT 200
    """
    df = pd.read_sql_query(query, _engine())
    if commodity and not df.empty:
        df = df[df["commodity"] == commodity]
    if category and not df.empty:
        df = df[df["categorized_as"] == category]
    return df


@st.cache_data(ttl=_CACHE_TTL_SECONDS)
def load_backtest_runs(limit: int = 25) -> pd.DataFrame:
    query = f"""
        SELECT id, started_at, finished_at, status, hit_rate, false_positive_rate,
               avg_latency_ms, predictions_total, notes
        FROM backtest_runs
        ORDER BY started_at DESC
        LIMIT {int(limit)}
    """
    return pd.read_sql_query(query, _engine())


@st.cache_data(ttl=_CACHE_TTL_SECONDS)
def load_backtest_predictions(run_id: int) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        SELECT id, backtest_run_id, event_id, commodity, predicted_direction,
               actual_direction, hit, latency_ms
        FROM event_predictions
        WHERE backtest_run_id = :run_id
        """,
        _engine(),
        params={"run_id": run_id},
    )


@st.cache_data(ttl=60)
def load_system_status() -> dict[str, Any]:
    status: dict[str, Any] = {"db_connected": False, "error": None}
    try:
        engine = _engine()
        with engine.connect() as conn:
            facts_count = (
                conn.exec_driver_sql("SELECT COUNT(*) FROM price_facts").scalar_one()
            )
            forecasts_count = (
                conn.exec_driver_sql("SELECT COUNT(*) FROM forecasts").scalar_one()
            )
            last_run = conn.exec_driver_sql(
                "SELECT MAX(finished_at) FROM ingestion_runs WHERE status = 'success'"
            ).scalar_one()
            month_start = datetime.now(UTC).replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )
            llm_cost_row = conn.exec_driver_sql(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM llm_calls "
                f"WHERE called_at >= '{month_start.isoformat()}'"
            ).scalar_one()
            alerts_24h = conn.exec_driver_sql(
                "SELECT COUNT(*) FROM alerts_sent "
                f"WHERE sent_at >= '{(datetime.now(UTC) - timedelta(hours=24)).isoformat()}'"
            ).scalar_one()
        status.update(
            db_connected=True,
            facts_count=int(facts_count),
            forecasts_count=int(forecasts_count),
            last_ingestion_at=last_run,
            llm_cost_month_usd=float(llm_cost_row or 0.0),
            alerts_last_24h=int(alerts_24h or 0),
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


def _mvp_status_badge(status: dict[str, Any]) -> str:
    """Coarse MVP progression indicator surfaced in the sidebar."""
    if not status.get("db_connected"):
        return "🔴 disconnected"
    if status.get("forecasts_count", 0) == 0:
        return "🟡 MVP-Zero (bootstrap)"
    if status.get("llm_cost_month_usd", 0.0) > 0:
        return "🟢 MVP+LLM"
    return "🟢 MVP-Zero"


def _render_sidebar() -> None:
    st.sidebar.header("System status")
    status = load_system_status()
    if not status["db_connected"]:
        st.sidebar.error(f"DB unreachable: {status.get('error')}")
        return
    st.sidebar.success("DB connected ✓")
    st.sidebar.metric("Facts (active)", status.get("facts_count", 0))
    st.sidebar.metric("Forecasts", status.get("forecasts_count", 0))
    st.sidebar.metric(
        "LLM cost (this month)",
        f"${status.get('llm_cost_month_usd', 0.0):.2f}",
    )
    st.sidebar.metric("Alerts (24h)", status.get("alerts_last_24h", 0))
    st.sidebar.write(f"**MVP status:** {_mvp_status_badge(status)}")

    last_run = status.get("last_ingestion_at")
    if last_run is None:
        st.sidebar.info("No successful ingestion yet.")
    else:
        try:
            if isinstance(last_run, str):
                last_run_dt = datetime.fromisoformat(last_run.replace("Z", "+00:00"))
            else:
                last_run_dt = last_run
            st.sidebar.write(f"**Last ingestion:** {last_run_dt}")
        except Exception:  # noqa: BLE001
            st.sidebar.write(f"**Last ingestion:** {last_run!s}")
    st.sidebar.caption("Cache TTL: 60–300s. Refresh page to force reload.")


# ---------------------------------------------------------------------------
# Tab 1: Latest Forecasts
# ---------------------------------------------------------------------------


def _render_latest_forecasts_tab() -> None:
    st.subheader("Latest Forecasts")
    df = load_latest_forecasts()
    if df.empty:
        st.info(
            "No forecasts yet. Run `make ingest && make forecast` to populate."
        )
        return

    stale_count = int(df["staleness_flag"].fillna(False).astype(bool).sum())
    if stale_count:
        st.warning(
            f"⚠️ {stale_count} forecast(s) are marked stale — supporting "
            "evidence has aged past the freshness gate."
        )

    with st.expander("Filters", expanded=True):
        col_a, col_b, col_c, col_d = st.columns(4)
        commodities = sorted(df["commodity"].unique().tolist())
        grades = sorted(df["grade"].unique().tolist())
        horizons = sorted(df["horizon"].unique().tolist())
        selected_commodities = col_a.multiselect(
            "Commodity", commodities, default=commodities
        )
        selected_grades = col_b.multiselect("Grade", grades, default=grades)
        selected_horizons = col_c.multiselect("Horizon", horizons, default=horizons)
        show_stale_only = col_d.checkbox("Show stale only", value=False)

    filtered = df[
        df["commodity"].isin(selected_commodities)
        & df["grade"].isin(selected_grades)
        & df["horizon"].isin(selected_horizons)
    ]
    if show_stale_only:
        filtered = filtered[filtered["staleness_flag"].fillna(False).astype(bool)]

    display = filtered.copy()
    display["direction"] = display["direction"].apply(_fmt_direction)
    display["confidence"] = display["confidence"].apply(_fmt_confidence)
    display["staleness"] = display["staleness_flag"].apply(_fmt_staleness)
    display["magnitude"] = display["magnitude_band"].fillna("-")

    st.dataframe(
        display[
            [
                "id",
                "commodity",
                "grade",
                "horizon",
                "direction",
                "magnitude",
                "confidence",
                "staleness",
                "generated_at",
                "human_reviewed",
                "model_version",
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )

    st.markdown("---")
    st.markdown("**Reasoning + review actions:**")
    client = _test_client()
    for _, row in filtered.iterrows():
        label = (
            f"#{row['id']} — {row['commodity']} / {row['grade']} / {row['horizon']} "
            f"→ {_fmt_direction(row['direction'])} "
            f"[{_fmt_confidence(row['confidence'])}]"
            f"{' 🧑‍⚖️ reviewed' if bool(row['human_reviewed']) else ''}"
        )
        with st.expander(label):
            st.write(row["reasoning"])
            st.caption(f"Evidence fact ids: {row.get('evidence_fact_ids')}")
            if bool(row["human_reviewed"]):
                st.info(
                    f"Reviewed: {row.get('human_reviewer_note') or '(no note)'}"
                )
            else:
                note = st.text_area(
                    "Reviewer note",
                    key=f"note_{row['id']}",
                    placeholder="Explain why you're publishing this forecast.",
                )
                if st.button("Mark reviewed", key=f"btn_review_{row['id']}"):
                    resp = client.post(
                        f"/forecasts/{int(row['id'])}/review",
                        json={"reviewer_note": note or "(no note)"},
                    )
                    if resp.status_code == 200:
                        st.success("Marked reviewed. Refresh to update.")
                    else:
                        st.error(f"Review failed: {resp.text}")


# ---------------------------------------------------------------------------
# Tab 2: Price History
# ---------------------------------------------------------------------------


def _render_price_history_tab() -> None:
    st.subheader("Price History")
    pairs_df = pd.read_sql_query(
        "SELECT DISTINCT commodity, grade FROM price_facts "
        "WHERE superseded_by_id IS NULL "
        "ORDER BY commodity, grade",
        _engine(),
    )
    if pairs_df.empty:
        st.info("No price facts yet — ingestion has not run.")
        return

    col_a, col_b, col_c = st.columns([2, 2, 1])
    commodities = sorted(pairs_df["commodity"].unique().tolist())
    commodity = col_a.selectbox("Commodity", commodities)
    grades = sorted(
        pairs_df[pairs_df["commodity"] == commodity]["grade"].unique().tolist()
    )
    grade = col_b.selectbox("Grade", grades)
    zoom = col_c.selectbox("Zoom", list(_ZOOM_CHOICES.keys()), index=1)

    df = load_price_history(commodity, grade)
    if df.empty:
        st.info("No history for this commodity/grade combination.")
        return

    if _ZOOM_CHOICES[zoom] is not None:
        cutoff = pd.Timestamp.utcnow().tz_localize(None) - pd.Timedelta(
            days=_ZOOM_CHOICES[zoom]
        )
        df = df[df["event_date"] >= cutoff]

    chart_df = df.set_index("event_date")[["value_numeric"]].rename(
        columns={"value_numeric": f"{commodity}/{grade} price"}
    )
    st.line_chart(chart_df)

    # Event calendar overlays — colored bands rendered as a summary table
    # underneath the chart (Streamlit does not expose native chart-band API).
    events_df = load_active_events(commodity)
    if not events_df.empty:
        st.caption("Active events overlapping the visible window:")
        window_min = df["event_date"].min()
        window_max = df["event_date"].max()
        overlaps = events_df[
            (events_df["active_end"] >= window_min)
            & (events_df["active_start"] <= window_max)
        ].copy()
        if not overlaps.empty:
            overlaps["colour"] = overlaps["event_type"].map(_EVENT_COLOURS).fillna(
                "rgba(96, 125, 139, 0.20)"
            )
            st.dataframe(
                overlaps[
                    [
                        "event_type",
                        "name",
                        "active_start",
                        "active_end",
                        "region_scope",
                        "status",
                        "colour",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
            )

    # Reconciliation conflicts as red diamond markers (via caption/table
    # — matplotlib-free path).
    conflicts_df = load_unresolved_conflicts(commodity=commodity)
    if not conflicts_df.empty:
        st.caption("🔺 Unresolved reconciliation conflicts:")
        st.dataframe(
            conflicts_df[
                [
                    "id",
                    "grade",
                    "timeframe_start",
                    "timeframe_end",
                    "categorized_as",
                    "description",
                ]
            ],
            use_container_width=True,
            hide_index=True,
        )

    st.markdown("**Underlying facts (most recent 200):**")
    show = df.tail(200).copy()
    st.dataframe(
        show,
        use_container_width=True,
        hide_index=True,
        column_config={"source_url": st.column_config.LinkColumn("source_url")},
    )


# ---------------------------------------------------------------------------
# Tab 3: Raw Facts (unchanged)
# ---------------------------------------------------------------------------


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
        selected_tiers = col3.multiselect("Source tier", tiers, default=tiers)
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
        column_config={"source_url": st.column_config.LinkColumn("source_url")},
    )


# ---------------------------------------------------------------------------
# Tab 4: Conflicts Inbox
# ---------------------------------------------------------------------------


_CONFLICT_CATEGORY_CHOICES: tuple[str, ...] = (
    "formal_vs_informal_trade",
    "different_measurement_basis",
    "different_market_location",
    "stale_vs_fresh",
    "source_tier_mismatch",
    "unknown",
)


def _render_conflicts_inbox_tab() -> None:
    st.subheader("Conflicts Inbox — unresolved")

    col_a, col_b = st.columns(2)
    commodity = col_a.selectbox("Commodity filter", ["", "large_cardamom", "ginger", "broom_grass"])
    category = col_b.selectbox("Category filter", ["", *_CONFLICT_CATEGORY_CHOICES])

    df = load_unresolved_conflicts(
        commodity=commodity or None, category=category or None
    )
    if df.empty:
        st.success("Nothing to resolve — every conflict is either closed or none exist.")
        return

    client = _test_client()
    for _, row in df.iterrows():
        label = (
            f"#{row['id']} {row['commodity']}/{row['grade']} — "
            f"{row['categorized_as']} — created {row['created_at']}"
        )
        with st.expander(label):
            st.write(row["description"])
            st.caption(f"Reasoning: {row['reasoning']}")
            st.caption(f"Involved fact ids: {row['fact_ids']}")

            note = st.text_area("Resolution note", key=f"conflict_note_{row['id']}")
            new_cat = st.selectbox(
                "Recategorize as",
                _CONFLICT_CATEGORY_CHOICES,
                key=f"conflict_cat_{row['id']}",
                index=_CONFLICT_CATEGORY_CHOICES.index(row["categorized_as"])
                if row["categorized_as"] in _CONFLICT_CATEGORY_CHOICES
                else 0,
            )
            if st.button("Resolve", key=f"conflict_resolve_{row['id']}"):
                resp = client.post(
                    f"/conflicts/{int(row['id'])}/resolve",
                    json={
                        "resolution_note": note or "(no note)",
                        "resolved_by": "dashboard-operator",
                        "recategorize_as": new_cat,
                    },
                )
                if resp.status_code == 200:
                    st.success("Resolved. Refresh page to refresh the inbox.")
                else:
                    st.error(f"Resolve failed: {resp.text}")


# ---------------------------------------------------------------------------
# Tab 5: Event Calendar
# ---------------------------------------------------------------------------


_EVENT_TYPE_CHOICES: tuple[str, ...] = tuple(_EVENT_COLOURS.keys())


def _render_event_calendar_tab() -> None:
    st.subheader("Event Calendar")

    df = load_active_events()
    if df.empty:
        st.info("No active or draft events yet — add one below.")
    else:
        st.dataframe(
            df[
                [
                    "id",
                    "event_type",
                    "name",
                    "commodity_scope",
                    "region_scope",
                    "active_start",
                    "active_end",
                    "status",
                    "recurrence",
                ]
            ],
            use_container_width=True,
            hide_index=True,
        )

    client = _test_client()
    st.markdown("### Add event (draft)")
    with st.form("add_event"):
        col_a, col_b = st.columns(2)
        event_type = col_a.selectbox("Type", _EVENT_TYPE_CHOICES)
        name = col_b.text_input("Name")
        description = st.text_area("Description")
        col_c, col_d = st.columns(2)
        start = col_c.date_input("Active start")
        end = col_d.date_input("Active end")
        col_e, col_f = st.columns(2)
        commodity_scope = col_e.multiselect(
            "Commodity scope", ["large_cardamom", "ginger", "broom_grass"]
        )
        region_scope = col_f.text_input("Region scope (optional)")
        submitted = st.form_submit_button("Create draft")
        if submitted:
            resp = client.post(
                "/events",
                json={
                    "event_type": event_type,
                    "name": name or "(unnamed)",
                    "description": description or "(no description)",
                    "active_start": start.isoformat(),
                    "active_end": end.isoformat(),
                    "commodity_scope": commodity_scope,
                    "region_scope": region_scope or None,
                },
            )
            if resp.status_code == 200:
                st.success(f"Created event #{resp.json()['id']} (status=draft).")
            else:
                st.error(f"Create failed: {resp.text}")

    st.markdown("### Approve / expire drafts")
    if not df.empty:
        drafts = df[df["status"] == "draft"]
        if drafts.empty:
            st.caption("No drafts to approve.")
        for _, ev in drafts.iterrows():
            cols = st.columns([4, 1, 1])
            cols[0].write(f"#{ev['id']} — {ev['name']} ({ev['event_type']})")
            if cols[1].button("Approve", key=f"approve_{ev['id']}"):
                resp = client.post(f"/events/{int(ev['id'])}/approve")
                st.write(resp.status_code, resp.text)
            if cols[2].button("Expire", key=f"expire_{ev['id']}"):
                resp = client.post(f"/events/{int(ev['id'])}/expire")
                st.write(resp.status_code, resp.text)


# ---------------------------------------------------------------------------
# Tab 6: Backtest Report
# ---------------------------------------------------------------------------


def _render_backtest_report_tab() -> None:
    st.subheader("Backtest Report")

    runs = load_backtest_runs(limit=25)
    if runs.empty:
        st.info("No backtest runs yet. Queue one below.")
    else:
        latest = runs.iloc[0].to_dict()
        cols = st.columns(4)
        cols[0].metric("Latest hit-rate", f"{latest.get('hit_rate') or 0:.2%}")
        cols[1].metric(
            "False-positive rate", f"{latest.get('false_positive_rate') or 0:.2%}"
        )
        cols[2].metric(
            "Avg latency (ms)", f"{float(latest.get('avg_latency_ms') or 0):.0f}"
        )
        cols[3].metric("Predictions", int(latest.get("predictions_total") or 0))

        st.dataframe(runs, use_container_width=True, hide_index=True)

        selected_run = st.selectbox(
            "Show per-event predictions for run id",
            runs["id"].tolist(),
        )
        preds = load_backtest_predictions(int(selected_run))
        st.caption(f"{len(preds)} prediction rows for run {selected_run}")
        if not preds.empty:
            st.dataframe(preds, use_container_width=True, hide_index=True)

    client = _test_client()
    if st.button("Run new backtest"):
        resp = client.post("/backtest/run")
        if resp.status_code == 200:
            st.success(f"Queued backtest #{resp.json()['id']} (status=running).")
        else:
            st.error(f"Failed: {resp.text}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:  # pragma: no cover - Streamlit entry, not unit-tested
    st.set_page_config(page_title=_PAGE_TITLE, layout="wide")
    st.title(_PAGE_TITLE)
    st.info(_BANNER)
    _render_sidebar()

    tabs = st.tabs(
        [
            "Latest Forecasts",
            "Price History",
            "Raw Facts",
            "Conflicts Inbox",
            "Event Calendar",
            "Backtest Report",
        ]
    )
    with tabs[0]:
        _render_latest_forecasts_tab()
    with tabs[1]:
        _render_price_history_tab()
    with tabs[2]:
        _render_raw_facts_tab()
    with tabs[3]:
        _render_conflicts_inbox_tab()
    with tabs[4]:
        _render_event_calendar_tab()
    with tabs[5]:
        _render_backtest_report_tab()


if __name__ == "__main__":  # pragma: no cover
    main()
