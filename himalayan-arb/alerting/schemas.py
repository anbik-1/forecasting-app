"""Alert schemas — frozen Pydantic models used across rules and channels.

The :class:`Alert` model is deliberately serialisable (all context values
must be JSON-safe).  Channels typically render the alert to JSON, a chat
message, an email body, etc.

Never put secrets in ``context``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Severity levels — ordered from least to most urgent.
# ---------------------------------------------------------------------------

Severity = Literal["info", "warning", "error", "critical"]
SEVERITY_ORDER: dict[Severity, int] = {
    "info": 0,
    "warning": 1,
    "error": 2,
    "critical": 3,
}


class Alert(BaseModel):
    """A single alert emitted by an :class:`~alerting.rules.AlertRule`.

    Frozen: rules produce alerts, channels consume them; nobody mutates.
    """

    model_config = ConfigDict(frozen=True)

    id: str = Field(
        default_factory=lambda: uuid.uuid4().hex,
        description="Globally-unique alert id (UUID4 hex).",
    )
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        description="When the alert was created (UTC).",
    )
    severity: Severity = Field(description="One of info / warning / error / critical.")
    rule_name: str = Field(description="Name of the rule that produced this alert.")
    title: str = Field(description="One-line human-readable title.")
    body: str = Field(description="Multi-line human-readable body.")
    context: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured, JSON-safe rule-specific context. Never secrets.",
    )
    deduplication_key: str = Field(
        description=(
            "Stable key used by ``alerts_sent`` to suppress duplicates within "
            "``Config.alert_dedup_window_hours``. Should be a rule-scoped, "
            "context-derived string (e.g. 'stale_source::indianspices')."
        ),
    )


class AlertRunSummary(BaseModel):
    """Return value of :func:`alerting.service.run_alert_cycle`.

    Purely informational; used by the CLI runner and by tests to assert on
    delivery outcomes without inspecting the DB directly.
    """

    model_config = ConfigDict(frozen=True)

    evaluated_rules: int
    alerts_generated: int
    alerts_deduped: int
    alerts_sent: int
    channels_used: list[str] = Field(default_factory=list)
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None


__all__ = ["Alert", "AlertRunSummary", "Severity", "SEVERITY_ORDER"]
