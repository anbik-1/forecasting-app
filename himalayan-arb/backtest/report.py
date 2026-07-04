"""Backtest report generator.

Two output formats:

* ``markdown`` — human-readable report attached to PRs.
* ``json`` — machine-readable, safe to check into CI artifacts.

The Markdown report follows a fixed structure so downstream tooling (PR
comment bots, dashboards) can grep for known section headings.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from backtest.schemas import BacktestResult, BacktestRunSummary

ReportFormat = Literal["markdown", "json"]


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.1f}%"


def _fmt_num(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}"


def _emoji_for_result(r: BacktestResult) -> str:
    if r.hit:
        return "✅"
    if r.predicted_direction == "insufficient_signal":
        return "⏸"
    return "❌"


def _events_table(results: list[BacktestResult]) -> str:
    lines = [
        "| Event | Predicted | Predicted Mag | Actual | Hit | Confidence | Stale | Latency (d) | Mag Match |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            "| {evt} | {pdir} | {pmag} | {adir} | {hit} | {conf} | {stale} | {lat} | {mm} |".format(
                evt=r.event_id,
                pdir=r.predicted_direction,
                pmag=r.predicted_magnitude or "—",
                adir=r.actual_direction,
                hit=_emoji_for_result(r),
                conf=r.confidence_predicted,
                stale="⚠" if r.staleness_predicted else "—",
                lat=_fmt_num(r.latency_days_to_signal, 1),
                mm=r.magnitude_match,
            )
        )
    return "\n".join(lines)


def _aggregates_block(summary: BacktestRunSummary) -> str:
    fp_rate = (
        summary.false_positives / summary.total_events
        if summary.total_events
        else 0.0
    )
    lines = [
        "## Aggregate metrics",
        "",
        f"- **Scenario:** `{summary.scenario_id}`",
        f"- **Model version:** `{summary.model_version}`",
        f"- **Layer B enabled:** `{summary.layer_b_enabled}`",
        f"- **Total events:** {summary.total_events}",
        f"- **Hits:** {summary.hits}",
        f"- **Hit rate:** {_fmt_pct(summary.hit_rate)}",
        f"- **False positives:** {summary.false_positives} "
        f"({_fmt_pct(fp_rate)})",
        f"- **Avg latency (days-to-signal):** "
        f"{_fmt_num(summary.avg_latency_days, 2)}",
        f"- **Magnitude — exact:** {summary.magnitude_exact}, "
        f"**partial:** {summary.magnitude_partial}",
        f"- **Run at (UTC):** {summary.run_at.isoformat()}",
        f"- **Correlation id:** `{summary.correlation_id or 'n/a'}`",
    ]
    return "\n".join(lines)


def _breakdown_block(
    title: str, table: dict[str, float]
) -> str:
    if not table:
        return f"### {title}\n\n_No entries._\n"
    lines = [f"### {title}", "", "| Key | Hit rate |", "|---|---|"]
    for key, val in sorted(table.items()):
        lines.append(f"| `{key}` | {_fmt_pct(val)} |")
    return "\n".join(lines)


def _markdown_report(summary: BacktestRunSummary) -> str:
    parts: list[str] = []
    parts.append("# Backtest Report")
    parts.append("")
    parts.append(_aggregates_block(summary))
    parts.append("")
    parts.append("## Per-event results")
    parts.append("")
    parts.append(_events_table(summary.results))
    parts.append("")
    parts.append(_breakdown_block("Per-commodity hit-rate", summary.per_commodity_hit_rate))
    parts.append("")
    parts.append(_breakdown_block("Per-horizon hit-rate", summary.per_horizon_hit_rate))
    parts.append("")
    parts.append("## Notes")
    parts.append("")
    parts.append(
        "- Point-in-time discipline enforced by `backtest.harness.BacktestHarness`.  "
        "See `aidlc-docs/inception/research/04-forecasting-methodology.md` §5."
    )
    parts.append(
        "- Broom-grass (Amriso) events intentionally omitted — "
        "`aidlc-docs/inception/research/01-market-analysis.md` §3.5 documents "
        "no verified single-shock events over the past decade."
    )
    return "\n".join(parts) + "\n"


def _json_report(summary: BacktestRunSummary) -> str:
    return json.dumps(summary.model_dump(mode="json"), indent=2, default=str)


def generate_report(
    summary: BacktestRunSummary,
    output_format: ReportFormat = "markdown",
) -> str:
    """Render ``summary`` as Markdown or JSON.

    Parameters
    ----------
    summary:
        The :class:`BacktestRunSummary` produced by
        :meth:`backtest.harness.BacktestHarness.run_scenario`.
    output_format:
        ``"markdown"`` (default) or ``"json"``.
    """
    if output_format == "markdown":
        return _markdown_report(summary)
    if output_format == "json":
        return _json_report(summary)
    raise ValueError(f"Unknown output_format: {output_format!r}")


__all__ = ["generate_report"]
