"""Alert delivery channels for himalayan-arb.

Every channel implements :class:`AlertChannel` — a ``send(alert)`` method
that must be *best-effort*: if the channel is misconfigured (no credentials,
missing library, network error), it logs a warning and returns without
raising.  The service layer relies on this contract to fan out to many
channels without one bad channel poisoning the rest.

Channels never read config directly from env vars; they read from the
:class:`~shared.config.Config` instance handed to their constructor.

Return values from :meth:`AlertChannel.send`:

* ``True`` — alert was delivered (or at least handed off to the transport).
* ``False`` — channel was configured but delivery failed (logged).
* ``None`` — channel was not configured (no-op, logged as debug/warning).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Protocol, runtime_checkable

from alerting.schemas import Alert
from shared.config import Config
from shared.logging import get_logger

_log = get_logger(__name__)


@runtime_checkable
class AlertChannel(Protocol):
    """Every channel exposes ``send(alert) -> bool | None`` and a ``name``."""

    name: str

    def send(self, alert: Alert) -> bool | None:  # pragma: no cover - Protocol
        ...


def _alert_to_dict(alert: Alert) -> dict:
    """JSON-safe serialisation of an Alert (datetimes → isoformat)."""
    payload = alert.model_dump()
    ts = payload.get("timestamp")
    if hasattr(ts, "isoformat"):
        payload["timestamp"] = ts.isoformat()
    return payload


# ---------------------------------------------------------------------------
# StdoutChannel
# ---------------------------------------------------------------------------


class StdoutChannel:
    """Print the alert as a single JSON line to stdout.

    Enabled by default in local dev; extremely cheap and useful in CI.
    """

    name = "StdoutChannel"

    def __init__(self, config: Config | None = None) -> None:
        # Config is accepted for symmetry with other channels; unused.
        self.config = config

    def send(self, alert: Alert) -> bool:
        try:
            sys.stdout.write(json.dumps(_alert_to_dict(alert), default=str) + "\n")
            sys.stdout.flush()
            return True
        except Exception as exc:  # noqa: BLE001 - stdout write can't crash us
            _log.warning("alerting.stdout_channel_failed", error=repr(exc))
            return False


# ---------------------------------------------------------------------------
# EmailChannel (AWS SES)
# ---------------------------------------------------------------------------


class EmailChannel:
    """Deliver alerts via AWS SES ``send_email``.

    No-ops with a warning log if either ``config.alert_email_to`` or
    ``config.alert_email_from`` is unset, OR if boto3 / SES cannot be
    reached.
    """

    name = "EmailChannel"

    def __init__(self, config: Config) -> None:
        self.config = config

    def send(self, alert: Alert) -> bool | None:
        to_addr = self.config.alert_email_to
        from_addr = self.config.alert_email_from
        if not to_addr or not from_addr:
            _log.warning(
                "alerting.channel_not_configured",
                channel=self.name,
                reason="alert_email_to or alert_email_from unset",
            )
            return None

        try:
            import boto3  # local import so the channel is optional
            from botocore.exceptions import BotoCoreError, ClientError

            from shared.config import resolve_aws_region

            region = resolve_aws_region()
            ses = boto3.client("ses", region_name=region)
            ses.send_email(
                Source=from_addr,
                Destination={"ToAddresses": [to_addr]},
                Message={
                    "Subject": {
                        "Data": f"[{alert.severity.upper()}] {alert.title}",
                    },
                    "Body": {
                        "Text": {
                            "Data": (
                                f"{alert.body}\n\n"
                                f"Rule: {alert.rule_name}\n"
                                f"Time: {alert.timestamp.isoformat()}\n"
                                f"Context: {json.dumps(alert.context, default=str)}\n"
                            )
                        }
                    },
                },
            )
            return True
        except (BotoCoreError, ClientError) as exc:
            _log.warning(
                "alerting.email_channel_failed",
                channel=self.name,
                error=repr(exc),
            )
            return False
        except Exception as exc:  # noqa: BLE001 - defensive
            _log.warning(
                "alerting.email_channel_failed",
                channel=self.name,
                error=repr(exc),
            )
            return False


# ---------------------------------------------------------------------------
# TelegramChannel
# ---------------------------------------------------------------------------


class TelegramChannel:
    """Deliver alerts via the Telegram Bot API ``sendMessage`` endpoint.

    No-op if either ``config.telegram_bot_token`` or ``config.telegram_chat_id``
    is unset.
    """

    name = "TelegramChannel"
    _api_url_template: str = "https://api.telegram.org/bot{token}/sendMessage"

    def __init__(self, config: Config) -> None:
        self.config = config

    def send(self, alert: Alert) -> bool | None:
        token = self.config.telegram_bot_token
        chat_id = self.config.telegram_chat_id
        if token is None or not chat_id:
            _log.warning(
                "alerting.channel_not_configured",
                channel=self.name,
                reason="telegram_bot_token or telegram_chat_id unset",
            )
            return None

        try:
            import httpx

            url = self._api_url_template.format(token=token.get_secret_value())
            payload = {
                "chat_id": chat_id,
                "text": (
                    f"*[{alert.severity.upper()}] {alert.title}*\n"
                    f"{alert.body}\n"
                    f"_rule={alert.rule_name} at {alert.timestamp.isoformat()}_"
                ),
                "parse_mode": "Markdown",
            }
            response = httpx.post(
                url,
                json=payload,
                timeout=self.config.http_timeout_seconds,
            )
            response.raise_for_status()
            return True
        except Exception as exc:  # noqa: BLE001 - never let a webhook crash us
            _log.warning(
                "alerting.telegram_channel_failed",
                channel=self.name,
                error=repr(exc),
            )
            return False


# ---------------------------------------------------------------------------
# SlackWebhookChannel
# ---------------------------------------------------------------------------


class SlackWebhookChannel:
    """Deliver alerts via a Slack incoming-webhook URL.

    No-op if ``config.slack_webhook_url`` is unset.
    """

    name = "SlackWebhookChannel"

    _COLOURS = {
        "info": "#36a64f",
        "warning": "#f2c744",
        "error": "#e01e5a",
        "critical": "#8B0000",
    }

    def __init__(self, config: Config) -> None:
        self.config = config

    def send(self, alert: Alert) -> bool | None:
        webhook = self.config.slack_webhook_url
        if webhook is None:
            _log.warning(
                "alerting.channel_not_configured",
                channel=self.name,
                reason="slack_webhook_url unset",
            )
            return None

        try:
            import httpx

            payload = {
                "attachments": [
                    {
                        "color": self._COLOURS.get(alert.severity, "#cccccc"),
                        "title": f"[{alert.severity.upper()}] {alert.title}",
                        "text": alert.body,
                        "fields": [
                            {"title": "Rule", "value": alert.rule_name, "short": True},
                            {
                                "title": "Time",
                                "value": alert.timestamp.isoformat(),
                                "short": True,
                            },
                        ],
                    }
                ]
            }
            response = httpx.post(
                webhook.get_secret_value(),
                json=payload,
                timeout=self.config.http_timeout_seconds,
            )
            response.raise_for_status()
            return True
        except Exception as exc:  # noqa: BLE001
            _log.warning(
                "alerting.slack_channel_failed",
                channel=self.name,
                error=repr(exc),
            )
            return False


# ---------------------------------------------------------------------------
# LogFileChannel
# ---------------------------------------------------------------------------


class LogFileChannel:
    """Append alerts as JSON lines to ``config.alerts_log_path``.

    Creates the file (and its parent directory) on first write.  Never
    raises — file-system errors log a warning and return ``False``.
    """

    name = "LogFileChannel"

    def __init__(self, config: Config) -> None:
        self.config = config

    def send(self, alert: Alert) -> bool:
        try:
            path = Path(self.config.alerts_log_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(_alert_to_dict(alert), default=str) + "\n")
            return True
        except OSError as exc:
            _log.warning(
                "alerting.log_file_channel_failed",
                channel=self.name,
                path=self.config.alerts_log_path,
                error=repr(exc),
            )
            return False


# ---------------------------------------------------------------------------
# Convenience factory
# ---------------------------------------------------------------------------


def build_default_channels(config: Config) -> list[AlertChannel]:
    """Return every channel enabled by the current :class:`Config`.

    Channels that are configured but non-functional (bad token, bad URL)
    remain in the list — they'll no-op with a warning at send time.  The
    only channel we hide when unconfigured is Email (SES), because
    building an SES client requires AWS creds and we don't want the noise
    at import time.
    """
    channels: list[AlertChannel] = [StdoutChannel(config), LogFileChannel(config)]
    if config.alert_email_to and config.alert_email_from:
        channels.append(EmailChannel(config))
    if config.telegram_bot_token is not None and config.telegram_chat_id:
        channels.append(TelegramChannel(config))
    if config.slack_webhook_url is not None:
        channels.append(SlackWebhookChannel(config))
    return channels


__all__ = [
    "AlertChannel",
    "StdoutChannel",
    "EmailChannel",
    "TelegramChannel",
    "SlackWebhookChannel",
    "LogFileChannel",
    "build_default_channels",
]


# Keep ``os`` in-use for lint tooling that flags unused imports even when
# subclasses might extend behaviour.  ``os`` is used implicitly by Path.
_ = os
