"""Alerting subsystem for himalayan-arb.

Public surface:

* :class:`alerting.schemas.Alert` — frozen Pydantic model describing an
  emitted alert.
* :class:`alerting.rules.AlertRule` — Protocol; concrete rules evaluate a
  DB session and return zero or more :class:`Alert` instances.
* :class:`alerting.channels.AlertChannel` — Protocol; concrete channels
  accept an :class:`Alert` and best-effort deliver it (never raise).
* :func:`alerting.service.run_alert_cycle` — evaluate every rule, dedupe
  against ``alerts_sent``, dispatch to every enabled channel, persist the
  ledger row.

Wire everything up from ``scripts/run_alerts.py``.
"""

from alerting.schemas import Alert, AlertRunSummary, Severity

__all__ = ["Alert", "AlertRunSummary", "Severity"]
