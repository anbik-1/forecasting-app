"""Query helpers for :class:`shared.models.EventCalendar`.

The forecast engine, backtest agent, and dashboard all call
:func:`active_events` (or its ``as_of_date`` variant) to answer
"which market-relevant events are firing on this date?"

The function handles the three recurrence patterns transparently:

* ``once`` — the literal ``[active_start, active_end]`` window is used.
* ``yearly`` — the ``(month, day)`` of ``active_start`` / ``active_end``
  is rolled forward to ``on_date.year`` (or the previous year if the
  window straddles a year boundary — e.g. Nov 1 → Feb 28).
* ``yearly_lunar_hijri`` — the row is treated as literal (per-year
  Ramadan windows are pre-materialised by :mod:`shared.seed_events`,
  so no runtime hijri conversion is needed).

Only rows with ``status='active'`` are considered.
"""

from __future__ import annotations

from datetime import date
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from shared.models import (
    RECURRENCE_ONCE,
    RECURRENCE_YEARLY,
    RECURRENCE_YEARLY_LUNAR_HIJRI,
    EventCalendar,
    EventStatus,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _replace_year(d: date, year: int) -> date:
    """Return ``d`` with its year replaced by ``year``.

    Handles Feb-29 by falling back to Feb-28 for non-leap years so that
    yearly recurrences never raise on leap-day edge cases.
    """
    try:
        return d.replace(year=year)
    except ValueError:
        # Feb 29 in a non-leap year — fall back to Feb 28.
        return d.replace(year=year, day=28)


def _yearly_window_contains(
    active_start: date, active_end: date, on_date: date
) -> bool:
    """Return True if ``on_date`` falls inside the ``yearly`` recurrence
    of ``[active_start, active_end]``.

    We rotate both endpoints into ``on_date.year`` (and, when the window
    straddles a year boundary, also into ``on_date.year - 1``) and check
    literal containment.  This handles both simple ('May 15 → Jul 15')
    and cross-year ('Nov 1 → Feb 28') windows.
    """
    on_year = on_date.year
    start_mmdd = (active_start.month, active_start.day)
    end_mmdd = (active_end.month, active_end.day)

    if start_mmdd <= end_mmdd:
        # In-year window (e.g. May 15 → Jul 15).
        rolled_start = _replace_year(active_start, on_year)
        rolled_end = _replace_year(active_end, on_year)
        return rolled_start <= on_date <= rolled_end

    # Cross-year window (e.g. Nov 1 → Feb 28).  Consider both wrap points.
    # Case A: window starts in previous calendar year and ends in current.
    rolled_start_prev = _replace_year(active_start, on_year - 1)
    rolled_end_curr = _replace_year(active_end, on_year)
    if rolled_start_prev <= on_date <= rolled_end_curr:
        return True

    # Case B: window starts in current calendar year and ends in next.
    rolled_start_curr = _replace_year(active_start, on_year)
    rolled_end_next = _replace_year(active_end, on_year + 1)
    return rolled_start_curr <= on_date <= rolled_end_next


def _fires_on(
    event: EventCalendar, on_date: date, commodity: str | None
) -> bool:
    """Return True if ``event`` is active on ``on_date`` for ``commodity``."""
    # Commodity filter — empty scope means all commodities.
    if commodity is not None:
        scope: list[str] = list(event.commodity_scope or [])
        if scope and commodity not in scope:
            return False

    # Date window per recurrence.
    if event.recurrence == RECURRENCE_ONCE:
        return event.active_start <= on_date <= event.active_end
    if event.recurrence == RECURRENCE_YEARLY:
        return _yearly_window_contains(
            event.active_start, event.active_end, on_date
        )
    if event.recurrence == RECURRENCE_YEARLY_LUNAR_HIJRI:
        # Pre-materialised per Gregorian year; treat as literal window.
        return event.active_start <= on_date <= event.active_end
    # Unknown recurrence — do not fire.
    return False


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def active_events(
    session: Session,
    on_date: date,
    commodity: str | None = None,
) -> list[EventCalendar]:
    """Return every ``ACTIVE`` :class:`EventCalendar` row firing on ``on_date``.

    Parameters
    ----------
    session:
        Open SQLAlchemy session.
    on_date:
        The Gregorian date to query for.
    commodity:
        Optional :class:`shared.models.Commodity` value string (e.g.
        ``"large_cardamom"``).  If provided, events whose
        ``commodity_scope`` is non-empty and does not include the value
        are filtered out.  Empty-scope events (``[]``) are treated as
        applying to all commodities.

    Returns
    -------
    list[EventCalendar]
        Every matching row, in stable order by ``active_start`` then ``id``.
    """
    stmt = (
        select(EventCalendar)
        .where(EventCalendar.status == EventStatus.ACTIVE)
        .order_by(EventCalendar.active_start.asc(), EventCalendar.id.asc())
    )
    rows: Iterable[EventCalendar] = session.execute(stmt).scalars()
    return [row for row in rows if _fires_on(row, on_date, commodity)]


__all__ = ["active_events"]
