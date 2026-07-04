"""Alert cycle orchestrator for himalayan-arb.

Given a list of rules and channels, :func:`run_alert_cycle`:

1. Evaluates every rule and collects alerts.
2. Filters out alerts whose ``deduplication_key`` was already emitted within
   ``config.alert_dedup_window_hours`` (from ``alerts_sent``).
3. Dispatches each surviving alert to every channel (best-effort, never
   raises).
4. Persists one ``alerts_sent`` row per dispatched alert, recording which
   channels actually accepted delivery.

Returns an :class:`~alerting.schemas.AlertRunSummary`.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from alerting.channels import AlertChannel
from alerting.rules import AlertRule, DEFAULT_RULES
from alerting.schemas import Alert, AlertRunSummary
from shared.config import Config
from shared.logging import get_logger
from shared.models import AlertSent

_log = get_logger(__name__)


def _dedup_hit(
    session: Session,
    dedup_key: str,
    window_hours: int,
    now: datetime,
) -> bool:
    """Return True if an ``alerts_sent`` row exists within the window."""
    cutoff = now - timedelta(hours=window_hours)
    exists = session.execute(
        select(AlertSent.id)
        .where(AlertSent.deduplication_key == dedup_key)
        .where(AlertSent.sent_at >= cutoff)
        .limit(1)
    ).first()
    return exists is not None


def _dispatch(alert: Alert, channels: Sequence[AlertChannel]) -> list[str]:
    """Send ``alert`` to every channel; return the names that accepted it."""
    delivered: list[str] = []
    for channel in channels:
        try:
            result = channel.send(alert)
        except Exception as exc:  # noqa: BLE001 - channels MUST NOT crash us
            _log.warning(
                "alerting.channel_uncaught_exception",
                channel=channel.name,
                alert_id=alert.id,
                error=repr(exc),
            )
            continue
        if result is True:
            delivered.append(channel.name)
    return delivered


def run_alert_cycle(
    session: Session,
    config: Config,
    channels: Sequence[AlertChannel],
    rules: Iterable[AlertRule] | None = None,
) -> AlertRunSummary:
    """Evaluate every rule, dedupe, dispatch, and record the outcome.

    Parameters
    ----------
    session:
        Live SQLAlchemy session with read access to the source tables and
        write access to ``alerts_sent``.
    config:
        Application config (thresholds, dedup window, channel creds).
    channels:
        Delivery channels.  Zero channels is legal — alerts are still
        deduped and persisted, they just aren't sent anywhere.
    rules:
        Optional custom rule list.  Defaults to
        :data:`alerting.rules.DEFAULT_RULES`.

    Returns
    -------
    AlertRunSummary
        Structured summary — evaluated rule count, alerts generated,
        deduped, sent, channels used.
    """
    rules_seq: tuple[AlertRule, ...] = tuple(rules) if rules is not None else DEFAULT_RULES
    started_at = datetime.now(UTC)

    _log.info(
        "alerting.cycle_start",
        rules=[r.name for r in rules_seq],
        channels=[c.name for c in channels],
    )

    generated: list[Alert] = []
    for rule in rules_seq:
        try:
            batch = rule.evaluate(session, config)
        except Exception as exc:  # noqa: BLE001 - rules MUST NOT crash the cycle
            _log.warning(
                "alerting.rule_uncaught_exception",
                rule=rule.name,
                error=repr(exc),
            )
            continue
        for alert in batch:
            generated.append(alert)

    _log.info("alerting.cycle_generated", count=len(generated))

    deduped: list[Alert] = []
    fresh: list[Alert] = []
    seen_in_batch: set[str] = set()
    for alert in generated:
        if alert.deduplication_key in seen_in_batch:
            deduped.append(alert)
            continue
        if _dedup_hit(session, alert.deduplication_key, config.alert_dedup_window_hours, started_at):
            deduped.append(alert)
            continue
        seen_in_batch.add(alert.deduplication_key)
        fresh.append(alert)

    channels_used_set: set[str] = set()
    sent_count = 0
    for alert in fresh:
        delivered = _dispatch(alert, channels)
        channels_used_set.update(delivered)

        session.add(
            AlertSent(
                alert_id=alert.id,
                rule_name=alert.rule_name,
                severity=alert.severity,
                deduplication_key=alert.deduplication_key,
                sent_at=alert.timestamp,
                channels_delivered=delivered,
                context=alert.context,
                title=alert.title,
                body=alert.body,
            )
        )
        sent_count += 1

    session.flush()

    finished_at = datetime.now(UTC)
    summary = AlertRunSummary(
        evaluated_rules=len(rules_seq),
        alerts_generated=len(generated),
        alerts_deduped=len(deduped),
        alerts_sent=sent_count,
        channels_used=sorted(channels_used_set),
        started_at=started_at,
        finished_at=finished_at,
    )
    _log.info(
        "alerting.cycle_complete",
        evaluated=summary.evaluated_rules,
        generated=summary.alerts_generated,
        deduped=summary.alerts_deduped,
        sent=summary.alerts_sent,
        channels=summary.channels_used,
    )
    return summary


__all__ = ["run_alert_cycle"]
