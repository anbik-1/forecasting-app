"""CLI runner for one alerting cycle.

Usage
-----
::

    python -m scripts.run_alerts

Reads config from environment / .env, opens a DB session, evaluates the
default rule set, deduplicates against ``alerts_sent`` and dispatches to
every configured channel (stdout + log-file by default, plus any of
email/telegram/slack that :meth:`shared.config.Config` was given creds for).

Exit codes:
    0 — cycle ran (regardless of whether any alerts fired)
    1 — cycle raised an unhandled exception
"""

from __future__ import annotations


def main() -> int:  # pragma: no cover - script entry point
    """Run one alert cycle and print a compact summary."""
    from alerting.channels import build_default_channels
    from alerting.service import run_alert_cycle
    from shared.config import Config
    from shared.db import session_scope
    from shared.logging import get_logger, set_correlation_id

    log = get_logger(__name__)
    set_correlation_id()

    try:
        config = Config()
        channels = build_default_channels(config)
        with session_scope(config=config) as session:
            summary = run_alert_cycle(session, config, channels)
    except Exception as exc:  # noqa: BLE001
        log.error("alerts.cycle_failed", error=repr(exc))
        return 1

    print(  # noqa: T201 - CLI summary line
        f"[alerts] rules={summary.evaluated_rules} "
        f"generated={summary.alerts_generated} "
        f"deduped={summary.alerts_deduped} "
        f"sent={summary.alerts_sent} "
        f"channels={summary.channels_used}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
