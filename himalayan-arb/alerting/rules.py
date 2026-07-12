"""Alert rules for himalayan-arb.

Each rule is a small class that implements :class:`AlertRule` and returns
zero or more :class:`~alerting.schemas.Alert` instances given a live DB
session and a :class:`~shared.config.Config`.

Rules are stateless: dedup is handled by
:func:`alerting.service.run_alert_cycle` against the ``alerts_sent`` ledger.

New rule?  Add it here, register it in
:data:`DEFAULT_RULES`, and update the tests.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, runtime_checkable

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from alerting.schemas import Alert
from shared.config import Config
from shared.logging import get_logger
from shared.models import (
    Commodity,
    Conflict,
    Forecast,
    IngestionRun,
    LLMCall,
    SourceRegistry,
)

_log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Protocol
# ---------------------------------------------------------------------------


@runtime_checkable
class AlertRule(Protocol):
    """Every rule must implement ``evaluate(session, config) -> list[Alert]``.

    Rules must be pure with respect to the session (read-only); mutating
    tables from a rule is a bug — that's what the service layer is for.
    """

    name: str

    def evaluate(self, session: Session, config: Config) -> list[Alert]:  # pragma: no cover - Protocol
        ...


def _utcnow() -> datetime:
    """Return an aware UTC ``datetime`` (avoid deprecation warnings from utcnow())."""
    return datetime.now(UTC)


def _as_aware_utc(dt: datetime | None) -> datetime | None:
    """Return ``dt`` as timezone-aware UTC, or ``None``.

    SQLite ships back naive datetimes even when the column is ``TIMESTAMPTZ``;
    normalise before we do arithmetic against ``datetime.now(UTC)``.
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


# ---------------------------------------------------------------------------
# StaleSourceRule
# ---------------------------------------------------------------------------


class StaleSourceRule:
    """Fire if any enabled source has ``last_success_at`` older than a threshold.

    Cardamom / ginger sources: ``config.stale_source_default_hours`` (24h).
    Amriso (broom grass) sources: ``config.stale_source_amriso_hours`` (168h).
    Severity: ``warning``.
    """

    name = "StaleSourceRule"

    def evaluate(self, session: Session, config: Config) -> list[Alert]:
        alerts: list[Alert] = []
        now = _utcnow()
        default_cutoff = now - timedelta(hours=config.stale_source_default_hours)
        amriso_cutoff = now - timedelta(hours=config.stale_source_amriso_hours)

        rows = session.execute(
            select(SourceRegistry).where(SourceRegistry.enabled.is_(True))
        ).scalars().all()

        for src in rows:
            relevance: Iterable[str] = src.commodity_relevance or []
            is_amriso = Commodity.BROOM_GRASS.value in relevance
            cutoff = amriso_cutoff if is_amriso else default_cutoff
            threshold_hours = (
                config.stale_source_amriso_hours
                if is_amriso
                else config.stale_source_default_hours
            )

            last_success = _as_aware_utc(src.last_success_at)
            if last_success is not None and last_success >= cutoff:
                continue

            age_hours: float | None
            if last_success is None:
                age_hours = None
                body_suffix = "never had a successful fetch"
            else:
                age_hours = round((now - last_success).total_seconds() / 3600.0, 1)
                body_suffix = f"last success was {age_hours}h ago"

            alerts.append(
                Alert(
                    severity="warning",
                    rule_name=self.name,
                    title=f"Source stale: {src.name}",
                    body=(
                        f"Source '{src.name}' (tier {src.tier}) {body_suffix}; "
                        f"threshold is {threshold_hours}h."
                    ),
                    context={
                        "source_id": src.id,
                        "source_name": src.name,
                        "tier": src.tier,
                        "last_success_at": (
                            last_success.isoformat() if last_success else None
                        ),
                        "threshold_hours": threshold_hours,
                        "age_hours": age_hours,
                    },
                    deduplication_key=f"stale_source::{src.name}",
                )
            )
        return alerts


# ---------------------------------------------------------------------------
# IngestionFailureRule
# ---------------------------------------------------------------------------


class IngestionFailureRule:
    """Fire if the last 3 ingestion_runs for a source were all 'failure'.

    Severity: ``error``.
    """

    name = "IngestionFailureRule"
    consecutive_failures_threshold: int = 3

    def evaluate(self, session: Session, config: Config) -> list[Alert]:
        del config  # unused
        alerts: list[Alert] = []
        source_ids = session.execute(
            select(SourceRegistry.id, SourceRegistry.name).where(
                SourceRegistry.enabled.is_(True)
            )
        ).all()

        for source_id, source_name in source_ids:
            recent = session.execute(
                select(IngestionRun.status, IngestionRun.finished_at, IngestionRun.error_message)
                .where(IngestionRun.source_id == source_id)
                .order_by(IngestionRun.started_at.desc())
                .limit(self.consecutive_failures_threshold)
            ).all()

            if len(recent) < self.consecutive_failures_threshold:
                continue
            if not all(status == "failure" for status, _, _ in recent):
                continue

            last_finished = _as_aware_utc(recent[0][1])
            alerts.append(
                Alert(
                    severity="error",
                    rule_name=self.name,
                    title=f"Ingestion failing: {source_name}",
                    body=(
                        f"The last {self.consecutive_failures_threshold} "
                        f"ingestion runs against '{source_name}' failed. "
                        f"Latest error: {recent[0][2] or '(no error message)'}"
                    ),
                    context={
                        "source_id": source_id,
                        "source_name": source_name,
                        "consecutive_failures": self.consecutive_failures_threshold,
                        "last_finished_at": (
                            last_finished.isoformat() if last_finished else None
                        ),
                    },
                    deduplication_key=f"ingestion_failure::{source_name}",
                )
            )
        return alerts


# ---------------------------------------------------------------------------
# HighConfidenceForecastRule
# ---------------------------------------------------------------------------


class HighConfidenceForecastRule:
    """Fire when a NEW ``confidence='high'`` forecast has no unresolved conflict.

    "New" means ``generated_at > now - lookback`` (default 1h).  If any
    unresolved :class:`Conflict` row touches the same (commodity, grade),
    the forecast is suppressed — the operator should adjudicate the
    conflict first.
    Severity: ``info``.
    """

    name = "HighConfidenceForecastRule"
    lookback_hours: int = 1

    def evaluate(self, session: Session, config: Config) -> list[Alert]:
        del config
        alerts: list[Alert] = []
        cutoff = _utcnow() - timedelta(hours=self.lookback_hours)

        forecasts = session.execute(
            select(Forecast)
            .where(Forecast.confidence == "high")
            .where(Forecast.generated_at >= cutoff)
        ).scalars().all()

        for fc in forecasts:
            conflict_exists = session.execute(
                select(func.count(Conflict.id)).where(
                    and_(
                        Conflict.commodity == fc.commodity,
                        Conflict.grade == fc.grade,
                        Conflict.resolved.is_(False),
                    )
                )
            ).scalar_one()
            if conflict_exists:
                continue

            alerts.append(
                Alert(
                    severity="info",
                    rule_name=self.name,
                    title=(
                        f"High-confidence forecast: {fc.commodity.value}"
                        f"/{fc.grade.value} → {fc.direction.value} ({fc.horizon})"
                    ),
                    body=fc.reasoning,
                    context={
                        "forecast_id": fc.id,
                        "commodity": fc.commodity.value,
                        "grade": fc.grade.value,
                        "horizon": fc.horizon,
                        "direction": fc.direction.value,
                        "magnitude_band": (
                            fc.magnitude_band.value if fc.magnitude_band else None
                        ),
                        "confidence": fc.confidence.value,
                        "model_version": fc.model_version,
                    },
                    deduplication_key=(
                        f"forecast_high::{fc.commodity.value}::"
                        f"{fc.grade.value}::{fc.horizon}::{fc.id}"
                    ),
                )
            )
        return alerts


# ---------------------------------------------------------------------------
# UnresolvedConflictAgeRule
# ---------------------------------------------------------------------------


class UnresolvedConflictAgeRule:
    """Fire if a Conflict row has ``resolved=False`` for > N days.

    Uses ``config.unresolved_conflict_age_days`` (default 7).
    Severity: ``warning``.
    """

    name = "UnresolvedConflictAgeRule"

    def evaluate(self, session: Session, config: Config) -> list[Alert]:
        alerts: list[Alert] = []
        cutoff = _utcnow() - timedelta(days=config.unresolved_conflict_age_days)

        rows = session.execute(
            select(Conflict).where(
                and_(Conflict.resolved.is_(False), Conflict.created_at < cutoff)
            )
        ).scalars().all()

        for cf in rows:
            created_at = _as_aware_utc(cf.created_at)
            age_days = (
                round((_utcnow() - created_at).total_seconds() / 86400.0, 1)
                if created_at
                else None
            )
            alerts.append(
                Alert(
                    severity="warning",
                    rule_name=self.name,
                    title=(
                        f"Unresolved conflict aging: #{cf.id} "
                        f"({cf.commodity.value}/{cf.grade.value})"
                    ),
                    body=(
                        f"Conflict #{cf.id} has been unresolved for {age_days} days "
                        f"(threshold {config.unresolved_conflict_age_days}). "
                        f"{cf.description}"
                    ),
                    context={
                        "conflict_id": cf.id,
                        "commodity": cf.commodity.value,
                        "grade": cf.grade.value,
                        "categorized_as": cf.categorized_as,
                        "age_days": age_days,
                    },
                    deduplication_key=f"conflict_age::{cf.id}",
                )
            )
        return alerts


# ---------------------------------------------------------------------------
# LLMCostSpikeRule
# ---------------------------------------------------------------------------


class LLMCostSpikeRule:
    """Fire if today's LLM cost exceeds ``config.llm_daily_cost_ceiling_usd``.

    "Today" is the UTC calendar day (``sent_at >= today_start_utc``).
    Severity: ``critical``.
    """

    name = "LLMCostSpikeRule"

    def evaluate(self, session: Session, config: Config) -> list[Alert]:
        now = _utcnow()
        today_start = datetime(now.year, now.month, now.day, tzinfo=UTC)

        total: Any = session.execute(
            select(func.coalesce(func.sum(LLMCall.cost_usd), 0.0)).where(
                LLMCall.called_at >= today_start
            )
        ).scalar_one()
        total_usd = float(total or 0.0)

        if total_usd <= config.llm_daily_cost_ceiling_usd:
            return []

        return [
            Alert(
                severity="critical",
                rule_name=self.name,
                title=f"LLM cost ceiling breached: ${total_usd:.2f}",
                body=(
                    f"Today's LLM spend is ${total_usd:.2f}, exceeding the "
                    f"configured ceiling of "
                    f"${config.llm_daily_cost_ceiling_usd:.2f}. "
                    "Investigate llm_calls for anomalies."
                ),
                context={
                    "cost_today_usd": total_usd,
                    "ceiling_usd": float(config.llm_daily_cost_ceiling_usd),
                    "day_utc": today_start.date().isoformat(),
                },
                deduplication_key=(
                    f"llm_cost_spike::{today_start.date().isoformat()}"
                ),
            )
        ]


# ---------------------------------------------------------------------------
# Default rule registry
# ---------------------------------------------------------------------------


DEFAULT_RULES: tuple[AlertRule, ...] = (
    StaleSourceRule(),
    IngestionFailureRule(),
    HighConfidenceForecastRule(),
    UnresolvedConflictAgeRule(),
    LLMCostSpikeRule(),
)


__all__ = [
    "AlertRule",
    "StaleSourceRule",
    "IngestionFailureRule",
    "HighConfidenceForecastRule",
    "UnresolvedConflictAgeRule",
    "LLMCostSpikeRule",
    "DEFAULT_RULES",
]
