"""Local-dev scheduler for himalayan-arb ingestion sources.

This package is **local-dev only**.  On AWS the scheduler is replaced by
EventBridge cron rules (one per source), each of which invokes the same
:mod:`ingestion` fetchers as a scheduled Lambda / Fargate task.  See
``aidlc-docs/inception/application-design/`` for the production topology.

Public API:
    :func:`worker.scheduler.build_scheduler` — factory returning a
    :class:`~worker.scheduler.Scheduler` instance ready to :meth:`run_forever`.
"""

from worker.scheduler import Scheduler, build_scheduler, default_fetchers

__all__ = ["Scheduler", "build_scheduler", "default_fetchers"]
