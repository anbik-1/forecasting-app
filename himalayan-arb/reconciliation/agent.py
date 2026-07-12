"""Reconciliation agent — detects and categorises price-fact divergences.

The agent is deliberately *read-only* against ``price_facts``: it only ever
appends rows to ``conflicts`` (or updates existing rows in-place when the
same conflict is re-detected, keeping the operator's resolution intact).

Algorithm
---------

1. Bucket every ``PriceFact`` with:

   * ``claim_type == PRICE``
   * a non-null ``value_numeric``
   * ``event_date`` inside ``[as_of - lookback_days, as_of]``

   into groups keyed by ``(commodity, grade)``.

2. For each group, compute ``max(value) / min(value)`` and flag as a
   conflict if the ratio exceeds the commodity-specific tolerance:

   * ``large_cardamom`` — 1.10
   * ``ginger`` — 1.15
   * ``broom_grass`` (Amriso) — 1.20

3. Categorise the divergence using the pair of facts at the extremes
   (min-price fact + max-price fact) by the first rule that matches:

   * different ``source_tier`` and > 15 % divergence → source_tier_mismatch
   * different ``location`` → different_market_location
   * one has 'informal' in ``extraction_note`` while the other has
     'official' or 'customs' → formal_vs_informal_trade
   * ``event_date`` differs by > 5 days → stale_vs_fresh
   * differing ``unit`` (e.g. INR/kg vs NPR/kg) → different_measurement_basis
   * otherwise → unknown

4. Upsert a :class:`~shared.models.Conflict` row.  Idempotency key is
   ``(commodity, grade, sorted(fact_ids))`` — same key → update reasoning
   only (do not clobber ``resolved`` / ``resolved_at`` / ``resolved_by``).

The agent is safe to schedule cron-style; running it every hour never
duplicates rows and never rewrites resolved conflicts.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Iterable

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from reconciliation.schemas import ReconciliationRunSummary
from shared.logging import get_logger
from shared.models import (
    ClaimType,
    Commodity,
    Conflict,
    ConflictCategory,
    Grade,
    PriceFact,
)


_LOGGER = get_logger(__name__)


# ---------------------------------------------------------------------------
# Tunables (no hardcoded values in call sites — everything flows through here)
# ---------------------------------------------------------------------------

#: Per-commodity max/min ratio above which facts are flagged as divergent.
DIVERGENCE_THRESHOLDS: dict[Commodity, float] = {
    Commodity.LARGE_CARDAMOM: 1.10,
    Commodity.GINGER: 1.15,
    Commodity.BROOM_GRASS: 1.20,
}

#: Divergence % above which a ``source_tier`` mismatch is the
#: dominant explanation (task rule).
SOURCE_TIER_MISMATCH_THRESHOLD_PCT: float = 15.0

#: ``event_date`` gap (in days) above which two facts are "stale vs fresh".
STALE_VS_FRESH_DAY_GAP: int = 5

#: Substrings we look for in ``extraction_note`` to detect an
#: informal-trade fact.  Case-insensitive.
_INFORMAL_MARKERS: tuple[str, ...] = ("informal",)

#: Substrings that mark an official / Customs fact.  Case-insensitive.
_OFFICIAL_MARKERS: tuple[str, ...] = ("official", "customs", "customs record")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _utcnow() -> datetime:
    """Return the current UTC time as a timezone-aware ``datetime``."""
    return datetime.now(timezone.utc)


def _numeric(value: Decimal | float | int | None) -> float:
    """Coerce a SQLAlchemy Numeric to a plain float for arithmetic."""
    if value is None:  # pragma: no cover - filtered upstream
        raise ValueError("value_numeric is None; call site should have filtered")
    return float(value)


def _has_marker(note: str | None, markers: Iterable[str]) -> bool:
    """Return True if ``note`` contains any of ``markers`` (case-insensitive)."""
    if not note:
        return False
    lowered = note.lower()
    return any(m.lower() in lowered for m in markers)


@dataclass(frozen=True)
class _CategorizationResult:
    """Categorization decision for a pair of extreme facts."""

    category: ConflictCategory
    reasoning: str


def _categorize_pair(
    low: PriceFact, high: PriceFact, divergence_pct: float
) -> _CategorizationResult:
    """Categorise a low/high extreme pair per the rules in the module docstring."""
    # 1. Source tier mismatch dominates when divergence is large enough.
    if (
        low.source_tier != high.source_tier
        and divergence_pct > SOURCE_TIER_MISMATCH_THRESHOLD_PCT
    ):
        return _CategorizationResult(
            ConflictCategory.SOURCE_TIER_MISMATCH,
            f"Divergence of {divergence_pct:.1f}% between facts of different "
            f"source tiers (tier-{low.source_tier} value={_numeric(low.value_numeric):.2f} "
            f"vs tier-{high.source_tier} value={_numeric(high.value_numeric):.2f}). "
            f"Rule: tier delta with >{SOURCE_TIER_MISMATCH_THRESHOLD_PCT:.0f}% gap "
            f"→ source_tier_mismatch.",
        )

    # 2. Different market locations.
    if (
        low.location is not None
        and high.location is not None
        and low.location.strip().lower() != high.location.strip().lower()
    ):
        return _CategorizationResult(
            ConflictCategory.DIFFERENT_MARKET_LOCATION,
            f"Prices observed in different markets: "
            f"{low.location!r} ({_numeric(low.value_numeric):.2f}) vs "
            f"{high.location!r} ({_numeric(high.value_numeric):.2f}). "
            f"Rule: distinct market locations → different_market_location.",
        )

    # 3. Formal (Customs / official) vs informal trade record.
    low_informal = _has_marker(low.extraction_note, _INFORMAL_MARKERS)
    high_informal = _has_marker(high.extraction_note, _INFORMAL_MARKERS)
    low_official = _has_marker(low.extraction_note, _OFFICIAL_MARKERS)
    high_official = _has_marker(high.extraction_note, _OFFICIAL_MARKERS)
    if (low_informal and high_official) or (high_informal and low_official):
        return _CategorizationResult(
            ConflictCategory.FORMAL_VS_INFORMAL_TRADE,
            "One fact tagged as informal-trade, the other as official / "
            "Customs record. Rule: informal↔official marker pair → "
            "formal_vs_informal_trade.",
        )

    # 4. Stale vs fresh: dates far apart.
    day_gap = abs((high.event_date - low.event_date).days)
    if day_gap > STALE_VS_FRESH_DAY_GAP:
        return _CategorizationResult(
            ConflictCategory.STALE_VS_FRESH,
            f"Event dates differ by {day_gap} days "
            f"({low.event_date} vs {high.event_date}); "
            f"threshold={STALE_VS_FRESH_DAY_GAP}. Rule: date gap "
            f"> {STALE_VS_FRESH_DAY_GAP}d → stale_vs_fresh.",
        )

    # 5. Different measurement basis (unit mismatch).
    if (
        low.unit is not None
        and high.unit is not None
        and low.unit.strip().lower() != high.unit.strip().lower()
    ):
        return _CategorizationResult(
            ConflictCategory.DIFFERENT_MEASUREMENT_BASIS,
            f"Units differ: {low.unit!r} vs {high.unit!r}. Numeric values "
            f"are not directly comparable without an FX/unit conversion. "
            f"Rule: unit mismatch → different_measurement_basis.",
        )

    # 6. Fallback.
    return _CategorizationResult(
        ConflictCategory.UNKNOWN,
        f"Detected divergence of {divergence_pct:.1f}% between two facts "
        f"({_numeric(low.value_numeric):.2f} vs "
        f"{_numeric(high.value_numeric):.2f}) but no specific structural "
        f"rule (tier / location / provenance / staleness / unit) matched. "
        f"Falling back to 'unknown' — human triage recommended.",
    )


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------


class ReconciliationAgent:
    """Detects and categorises materially-divergent price-fact groups.

    Instances are cheap to construct and hold no state; :meth:`run` may
    be called repeatedly.  The agent is idempotent: running it twice with
    the same underlying facts writes rows the first time and updates
    (never duplicates) them the second time.
    """

    def __init__(
        self,
        *,
        divergence_thresholds: dict[Commodity, float] | None = None,
    ) -> None:
        """Optionally override the per-commodity divergence thresholds
        (useful for tests / calibration).
        """
        self._thresholds = (
            dict(divergence_thresholds)
            if divergence_thresholds is not None
            else dict(DIVERGENCE_THRESHOLDS)
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(
        self,
        session: Session,
        lookback_days: int = 7,
        *,
        as_of: date | None = None,
    ) -> ReconciliationRunSummary:
        """Detect conflicts in the lookback window and persist them.

        Parameters
        ----------
        session:
            An open SQLAlchemy session.  The caller commits.
        lookback_days:
            Size of the sliding window (in days).  Facts with
            ``event_date < as_of - lookback_days`` are ignored.
        as_of:
            Reference date for the window.  Defaults to the current UTC
            date.  Overridable for deterministic tests.

        Returns
        -------
        ReconciliationRunSummary
        """
        started_at = _utcnow()
        correlation_id = str(uuid.uuid4())
        as_of_date = as_of if as_of is not None else datetime.now(timezone.utc).date()
        window_start = as_of_date - timedelta(days=lookback_days)

        _LOGGER.info(
            "reconciliation.run.start",
            correlation_id=correlation_id,
            lookback_days=lookback_days,
            as_of=as_of_date.isoformat(),
            window_start=window_start.isoformat(),
        )

        groups = self._load_price_fact_groups(session, window_start, as_of_date)

        conflicts_found = 0
        conflicts_new = 0
        for (commodity, grade), facts in groups.items():
            outcome = self._process_group(session, commodity, grade, facts)
            if outcome is None:
                continue
            conflicts_found += 1
            if outcome:
                conflicts_new += 1

        session.flush()

        finished_at = _utcnow()
        summary = ReconciliationRunSummary(
            started_at=started_at,
            finished_at=finished_at,
            conflicts_found=conflicts_found,
            conflicts_new=conflicts_new,
            correlation_id=correlation_id,
        )
        _LOGGER.info(
            "reconciliation.run.finish",
            correlation_id=correlation_id,
            conflicts_found=conflicts_found,
            conflicts_new=conflicts_new,
            duration_ms=int(
                (finished_at - started_at).total_seconds() * 1000
            ),
        )
        return summary

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _load_price_fact_groups(
        self,
        session: Session,
        window_start: date,
        window_end: date,
    ) -> dict[tuple[Commodity, Grade], list[PriceFact]]:
        """Return ``{(commodity, grade): [facts]}`` for facts in-window."""
        stmt = select(PriceFact).where(
            and_(
                PriceFact.claim_type == ClaimType.PRICE,
                PriceFact.value_numeric.is_not(None),
                PriceFact.event_date >= window_start,
                PriceFact.event_date <= window_end,
            )
        )
        facts = list(session.execute(stmt).scalars())
        groups: dict[tuple[Commodity, Grade], list[PriceFact]] = defaultdict(list)
        for f in facts:
            groups[(f.commodity, f.grade)].append(f)
        return groups

    def _process_group(
        self,
        session: Session,
        commodity: Commodity,
        grade: Grade,
        facts: list[PriceFact],
    ) -> bool | None:
        """Detect + upsert a conflict for one (commodity, grade) group.

        Returns
        -------
        None
            No conflict detected (group is within threshold or has < 2 facts).
        True
            A new conflict row was inserted.
        False
            An existing conflict row was updated (idempotent rerun).
        """
        if len(facts) < 2:
            return None

        threshold = self._thresholds.get(commodity)
        if threshold is None:
            _LOGGER.warning(
                "reconciliation.threshold_missing",
                commodity=commodity.value,
            )
            return None

        values = [(_numeric(f.value_numeric), f) for f in facts]
        low_value, low_fact = min(values, key=lambda vf: vf[0])
        high_value, high_fact = max(values, key=lambda vf: vf[0])

        if low_value <= 0:  # divide-by-zero + nonsense guard
            return None

        ratio = high_value / low_value
        if ratio <= threshold:
            return None

        divergence_pct = (high_value / low_value - 1.0) * 100.0
        categorization = _categorize_pair(low_fact, high_fact, divergence_pct)

        fact_ids = sorted(f.id for f in facts)
        event_dates = [f.event_date for f in facts]
        timeframe_start = min(event_dates)
        timeframe_end = max(event_dates)

        description = (
            f"{commodity.value}/{grade.value}: "
            f"{len(facts)} facts in window "
            f"[{timeframe_start} … {timeframe_end}], price range "
            f"{low_value:.2f}–{high_value:.2f} "
            f"({divergence_pct:.1f}% divergence; threshold "
            f"{(threshold - 1.0) * 100:.0f}%)."
        )

        existing = self._find_existing_conflict(
            session, commodity, grade, fact_ids
        )
        if existing is not None:
            # Idempotent update — never clobber resolution state.
            existing.description = description
            existing.reasoning = categorization.reasoning
            existing.categorized_as = categorization.category.value
            existing.timeframe_start = timeframe_start
            existing.timeframe_end = timeframe_end
            return False

        conflict = Conflict(
            fact_ids=fact_ids,
            commodity=commodity,
            grade=grade,
            timeframe_start=timeframe_start,
            timeframe_end=timeframe_end,
            description=description,
            reasoning=categorization.reasoning,
            categorized_as=categorization.category.value,
            resolved=False,
        )
        session.add(conflict)
        return True

    def _find_existing_conflict(
        self,
        session: Session,
        commodity: Commodity,
        grade: Grade,
        fact_ids: list[int],
    ) -> Conflict | None:
        """Return the existing conflict matching (commodity, grade, fact_ids)
        or None.

        We match on (commodity, grade) + the sorted fact-id list.  Since
        ``fact_ids`` is stored as JSON, we compare in Python.
        """
        stmt = select(Conflict).where(
            Conflict.commodity == commodity,
            Conflict.grade == grade,
        )
        target = sorted(fact_ids)
        for row in session.execute(stmt).scalars():
            row_ids = sorted(row.fact_ids or [])
            if row_ids == target:
                return row
        return None


__all__ = [
    "ReconciliationAgent",
    "DIVERGENCE_THRESHOLDS",
    "SOURCE_TIER_MISMATCH_THRESHOLD_PCT",
    "STALE_VS_FRESH_DAY_GAP",
]
