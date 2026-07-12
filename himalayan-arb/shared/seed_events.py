"""Idempotent seeder for :class:`shared.models.EventCalendar`.

Populates the event calendar with three cohorts:

1. **Recurring calendar events** (``recurrence='yearly'``) — harvest windows,
   Nepali festivals, wedding-season demand, monsoon border-logistics risk.

2. **Ramadan cardamom demand** (``recurrence='yearly_lunar_hijri'``) — one
   materialised Gregorian window per Hijri Ramadan month for 2024–2028,
   computed via ``hijri-converter`` at seed time so there is no runtime
   hijri conversion.

3. **One-off historical shock events** (``recurrence='once'``, status
   ``EXPIRED``) — the boom/bust events documented in
   ``aidlc-docs/inception/research/01-market-analysis.md``.  These are
   used by the backtest agent for point-in-time forecast replay; they
   are intentionally seeded ``EXPIRED`` so they never fire for
   forward-looking forecasts.

All seeders are idempotent — a row is uniquely identified by its
``name`` + ``active_start`` + ``active_end`` triple, and repeat runs
insert nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

from hijri_converter import Hijri
from sqlalchemy import select
from sqlalchemy.orm import Session

from shared.models import (
    RECURRENCE_ONCE,
    RECURRENCE_YEARLY,
    RECURRENCE_YEARLY_LUNAR_HIJRI,
    Commodity,
    EventCalendar,
    EventStatus,
    EventType,
)


# ---------------------------------------------------------------------------
# Constants (no hardcoded values escape this module)
# ---------------------------------------------------------------------------

#: Gregorian year range over which we materialise Ramadan windows.
_RAMADAN_START_YEAR = 2024
_RAMADAN_END_YEAR = 2028

#: All-commodity marker (per :func:`active_events` semantics — empty list
#: means "applies to every commodity").
_ALL_COMMODITIES: list[str] = []

#: Seed rows are attributed to this actor.  Kept as a named constant so
#: the FastAPI editor endpoints can distinguish system-seeded rows.
_SEED_CREATOR = "system"


# ---------------------------------------------------------------------------
# Recurring yearly events (Gregorian calendar)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _YearlyEventSpec:
    """Declarative description of one recurring yearly event."""

    name: str
    event_type: EventType
    description: str
    active_start: date
    active_end: date
    commodity_scope: list[str]
    region_scope: str | None = None
    source_reference: str | None = None


# NB: any year works for active_start / active_end because the ``yearly``
# recurrence semantics ignore the year component at query time.  We pick
# 2024 as a canonical anchor.
_YEAR_ANCHOR = 2024

_YEARLY_EVENTS: tuple[_YearlyEventSpec, ...] = (
    _YearlyEventSpec(
        name="Large Cardamom Harvest",
        event_type=EventType.HARVEST_START,
        description=(
            "Peak harvest window for Nepal large cardamom (Amomum "
            "subulatum) in Eastern Nepal (Taplejung, Panchthar, Ilam, "
            "Sankhuwasabha). Historically pushes new-crop grades DOWN, "
            "though 2024/2025 both saw prices rise on Ramadan forward-buying."
        ),
        active_start=date(_YEAR_ANCHOR, 10, 1),
        active_end=date(_YEAR_ANCHOR, 11, 30),
        commodity_scope=[Commodity.LARGE_CARDAMOM.value],
        region_scope="Eastern Nepal (Taplejung/Panchthar/Ilam/Sankhuwasabha)",
        source_reference="research/01-market-analysis.md §1.4",
    ),
    _YearlyEventSpec(
        name="Ginger Harvest (Fresh)",
        event_type=EventType.HARVEST_START,
        description=(
            "Fresh (kacho aduwa) ginger harvest window; supply-side "
            "downward pressure on fresh prices, milder on dried."
        ),
        active_start=date(_YEAR_ANCHOR, 5, 15),
        active_end=date(_YEAR_ANCHOR, 7, 15),
        commodity_scope=[Commodity.GINGER.value],
        region_scope="Palpa, Salyan, Ilam, Panchthar",
        source_reference="research/01-market-analysis.md §2.4",
    ),
    _YearlyEventSpec(
        name="Amriso (Broom Grass) Harvest",
        event_type=EventType.HARVEST_START,
        description=(
            "Nepal broom grass (Thysanolaena maxima) harvest and post-"
            "harvest curing window. Supply peak. Weak instrumentation; "
            "no daily reference price."
        ),
        active_start=date(_YEAR_ANCHOR, 11, 1),
        active_end=date(_YEAR_ANCHOR + 1, 2, 28),  # cross-year window
        commodity_scope=[Commodity.BROOM_GRASS.value],
        region_scope="Eastern hills",
        source_reference="research/01-market-analysis.md §3",
    ),
    _YearlyEventSpec(
        name="Dashain Festival Demand Spike",
        event_type=EventType.FESTIVAL_DEMAND,
        description=(
            "Nepal's largest festival window; broad-based domestic demand "
            "spike across every commodity in the household spice basket."
        ),
        active_start=date(_YEAR_ANCHOR, 9, 25),
        active_end=date(_YEAR_ANCHOR, 10, 15),
        commodity_scope=_ALL_COMMODITIES,
        region_scope="Nepal",
        source_reference="research/04-forecasting-methodology.md §4",
    ),
    _YearlyEventSpec(
        name="Tihar Festival Demand",
        event_type=EventType.FESTIVAL_DEMAND,
        description=(
            "Diwali/Tihar demand window; broom grass (amriso) sees the "
            "strongest pull (traditional broom gifting), with smaller "
            "cardamom / ginger festive baking demand."
        ),
        active_start=date(_YEAR_ANCHOR, 10, 20),
        active_end=date(_YEAR_ANCHOR, 11, 10),
        commodity_scope=_ALL_COMMODITIES,
        region_scope="Nepal + India (Diwali)",
        source_reference="research/04-forecasting-methodology.md §4",
    ),
    _YearlyEventSpec(
        name="Indian Wedding Season Demand",
        event_type=EventType.WEDDING_SEASON,
        description=(
            "Indian wedding-season demand pull. Large cardamom sees the "
            "biggest impact — it is a staple biryani and mithai spice; "
            "Indian re-exporters buy forward from Nepali traders."
        ),
        active_start=date(_YEAR_ANCHOR, 11, 1),
        active_end=date(_YEAR_ANCHOR + 1, 2, 28),  # cross-year window
        commodity_scope=[Commodity.LARGE_CARDAMOM.value],
        region_scope="India",
        source_reference="research/04-forecasting-methodology.md §4",
    ),
    _YearlyEventSpec(
        name="Chinese New Year Cardamom Demand",
        event_type=EventType.FESTIVAL_DEMAND,
        description=(
            "Chinese New Year / Spring Festival demand for large "
            "cardamom via re-export chains through Delhi/Amritsar."
        ),
        active_start=date(_YEAR_ANCHOR, 1, 15),
        active_end=date(_YEAR_ANCHOR, 2, 20),
        commodity_scope=[Commodity.LARGE_CARDAMOM.value],
        region_scope="China (via India re-export)",
        source_reference="research/04-forecasting-methodology.md §4",
    ),
    _YearlyEventSpec(
        name="Monsoon Border Logistics Disruption Risk",
        event_type=EventType.WEATHER_ANOMALY,
        description=(
            "Elevated risk window for monsoon-driven border-logistics "
            "disruption at Kakarvitta / Panitanki / Nepalgunj (truck "
            "delays, landslides, temporary road closures). Not a "
            "certainty; treat as a background risk bias."
        ),
        active_start=date(_YEAR_ANCHOR, 6, 15),
        active_end=date(_YEAR_ANCHOR, 9, 15),
        commodity_scope=_ALL_COMMODITIES,
        region_scope="Panitanki-Kakarvitta / Nepalgunj corridor",
        source_reference="research/01-market-analysis.md §1.2 and §1.7",
    ),
)


# ---------------------------------------------------------------------------
# One-off historical shock events
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _OneOffEventSpec:
    """Declarative description of one historical shock event."""

    name: str
    event_type: EventType
    description: str
    active_start: date
    active_end: date
    commodity_scope: list[str]
    region_scope: str | None = None
    source_reference: str | None = None


_HISTORICAL_SHOCKS: tuple[_OneOffEventSpec, ...] = (
    # -------- Explicit events from the task spec --------
    _OneOffEventSpec(
        name="Ginger price collapse (Indian import surge)",
        event_type=EventType.QUARANTINE_EVENT,
        description=(
            "Multi-year collapse of Nepali ginger prices (Rs 170/kg "
            "FY 2012/13 → Rs 10–15/kg FY 2016/17) triggered by January "
            "2016 Indian border block at Kakarvitta and subsequent "
            "recovery of Indian domestic production. Cross-border "
            "arbitrage evaporated."
        ),
        active_start=date(2016, 5, 1),
        active_end=date(2017, 12, 31),
        commodity_scope=[Commodity.GINGER.value],
        region_scope="Nepal ↔ India (Kakarvitta / Nepalgunj)",
        source_reference="research/01-market-analysis.md §5.3",
    ),
    _OneOffEventSpec(
        name="India border quarantine on Nepali ginger (COVID)",
        event_type=EventType.BORDER_CLOSURE,
        description=(
            "COVID-era Panitanki / Kakarvitta truck halts and Indian "
            "customs delays crashed Nepali ginger prices by >60%. "
            "Cardamom and broom grass trucks were caught in the same "
            "cross-border friction."
        ),
        active_start=date(2020, 3, 15),
        active_end=date(2020, 12, 31),
        commodity_scope=[Commodity.GINGER.value],
        region_scope="Panitanki-Kakarvitta / Bhairahawa",
        source_reference="research/01-market-analysis.md §5.3",
    ),
    _OneOffEventSpec(
        name="Cardamom pricing collapse (post-2018)",
        event_type=EventType.OTHER,
        description=(
            "Large cardamom price contraction on tightening Indian "
            "demand and Nepal-side output recovery, bottoming into "
            "mid-2019."
        ),
        active_start=date(2018, 9, 1),
        active_end=date(2019, 6, 30),
        commodity_scope=[Commodity.LARGE_CARDAMOM.value],
        region_scope="Nepal ↔ India",
        source_reference="research/01-market-analysis.md §5.3",
    ),
    _OneOffEventSpec(
        name="Cardamom export surge (Indian demand pull, Ramadan 2025)",
        event_type=EventType.FESTIVAL_DEMAND,
        description=(
            "Record-earning window for Nepal large cardamom exports "
            "(Rs 12.01 billion on 6,034 tonnes reported in FY 2025/26 "
            "11-month data). Indian re-exporters forward-bought for "
            "Ramadan 2025 and beyond."
        ),
        active_start=date(2025, 1, 1),
        active_end=date(2025, 6, 30),
        commodity_scope=[Commodity.LARGE_CARDAMOM.value],
        region_scope="Nepal exports (Kakarvitta)",
        source_reference="research/01-market-analysis.md §5.3",
    ),
    # -------- Additional events drawn from research/01-market-analysis.md --------
    _OneOffEventSpec(
        name="January 2016 Kakarvitta ginger border block",
        event_type=EventType.BORDER_CLOSURE,
        description=(
            "Unannounced India-side block on Nepali ginger at "
            "Kakarvitta; officials cited no formal reason, traders "
            "reported alleged pesticide-residue and quarantine-pest "
            "pretexts. Bhairahawa stayed open, indicating selective "
            "rather than blanket enforcement."
        ),
        active_start=date(2016, 1, 1),
        active_end=date(2016, 4, 30),
        commodity_scope=[Commodity.GINGER.value],
        region_scope="Kakarvitta (Mechi customs)",
        source_reference="research/01-market-analysis.md §1.6 / §2.6",
    ),
    _OneOffEventSpec(
        name="2016 large cardamom Rs 3,000/kg peak",
        event_type=EventType.OTHER,
        description=(
            "Nepal large cardamom hit its all-time nominal peak "
            "(~Rs 3,000/kg) on Sikkim/Bhutan production dip and viral "
            "disease pressure in India-side plantations."
        ),
        active_start=date(2016, 6, 1),
        active_end=date(2016, 12, 31),
        commodity_scope=[Commodity.LARGE_CARDAMOM.value],
        region_scope="Nepal / Sikkim / Bhutan",
        source_reference="research/01-market-analysis.md §1.5",
    ),
    _OneOffEventSpec(
        name="Mid-2022 large cardamom Rs 700/kg trough",
        event_type=EventType.OTHER,
        description=(
            "Post-COVID logistics normalisation combined with a Nepal "
            "bumper crop drove large cardamom to a ~Rs 700/kg trough — "
            "roughly a 4× peak-to-trough range within eight years."
        ),
        active_start=date(2022, 5, 1),
        active_end=date(2022, 9, 30),
        commodity_scope=[Commodity.LARGE_CARDAMOM.value],
        region_scope="Nepal",
        source_reference="research/01-market-analysis.md §1.5",
    ),
    _OneOffEventSpec(
        name="January 2025 cross-border ginger collapse",
        event_type=EventType.OTHER,
        description=(
            "Indian domestic ginger price collapsed Rs 120 → Rs 25/kg "
            "in twelve months (Times of India, Jan 2025); cross-border "
            "arbitrage evaporated and Mechi customs ginger exports fell "
            "−59.7% YoY in FY 2024/25."
        ),
        active_start=date(2025, 1, 1),
        active_end=date(2025, 6, 30),
        commodity_scope=[Commodity.GINGER.value],
        region_scope="Nepal ↔ India",
        source_reference="research/01-market-analysis.md §1.5 / §2.6",
    ),
    _OneOffEventSpec(
        name="June 2020 Panitanki truck halts (cardamom + amriso)",
        event_type=EventType.BORDER_CLOSURE,
        description=(
            "COVID-era Panitanki-Kakarvitta truck halts hit cardamom "
            "and broom grass shipments simultaneously, alongside the "
            "concurrent ginger crash. Amriso movement to Siliguri "
            "manufacturers stalled."
        ),
        active_start=date(2020, 6, 1),
        active_end=date(2020, 8, 31),
        commodity_scope=[
            Commodity.LARGE_CARDAMOM.value,
            Commodity.BROOM_GRASS.value,
        ],
        region_scope="Panitanki-Kakarvitta",
        source_reference="research/01-market-analysis.md §1.2",
    ),
    _OneOffEventSpec(
        name="Pre-Ramadan 2025 cardamom demand surge",
        event_type=EventType.FESTIVAL_DEMAND,
        description=(
            "Q4 2024 / Q1 2025 cardamom rally from Rs 2,075 into the "
            "Rs 2,350+ range on Middle-East / Gulf pre-Ramadan forward "
            "buying via Indian re-exporters (Delhi/Amritsar → Pakistan "
            "→ Gulf chain)."
        ),
        active_start=date(2024, 12, 27),
        active_end=date(2025, 3, 31),
        commodity_scope=[Commodity.LARGE_CARDAMOM.value],
        region_scope="Nepal exports → India re-export → Gulf",
        source_reference="research/04-forecasting-methodology.md §4 (E10)",
    ),
)


# ---------------------------------------------------------------------------
# Ramadan window materialisation (yearly_lunar_hijri)
# ---------------------------------------------------------------------------


def _hijri_to_greg(year: int, month: int, day: int) -> date:
    """Convert a Hijri (Y, M, D) to a Python :class:`date`."""
    g = Hijri(year, month, day).to_gregorian()
    return date(g.year, g.month, g.day)


def _compute_ramadan_windows(
    start_year: int, end_year: int
) -> list[tuple[date, date]]:
    """Return every Ramadan Gregorian window whose start falls in
    ``[start_year, end_year]``.

    Ramadan can be 29 or 30 days; we compute the exact end by taking
    Shawwal 1 and subtracting one day so we never off-by-one.
    """
    windows: list[tuple[date, date]] = []
    # Hijri years to consider — Ramadan 1445 = 2024-03-11, 1450 ≈ 2028-12.
    # Sweep a generous range and filter by Gregorian year of ``start``.
    for hijri_year in range(1444, 1452):
        try:
            ramadan_1 = _hijri_to_greg(hijri_year, 9, 1)
            shawwal_1 = _hijri_to_greg(hijri_year, 10, 1)
        except (OverflowError, ValueError):  # pragma: no cover - defensive
            continue
        ramadan_end = shawwal_1 - timedelta(days=1)
        if start_year <= ramadan_1.year <= end_year:
            windows.append((ramadan_1, ramadan_end))
    return windows


def _build_ramadan_events() -> tuple[_OneOffEventSpec, ...]:
    """Build one :class:`_OneOffEventSpec` per Gregorian Ramadan window.

    We tag each row with ``recurrence='yearly_lunar_hijri'`` (mapped
    at seed time in :func:`seed_events`) — the shape of the record is
    otherwise identical to a one-off event.
    """
    specs: list[_OneOffEventSpec] = []
    for start, end in _compute_ramadan_windows(
        _RAMADAN_START_YEAR, _RAMADAN_END_YEAR
    ):
        specs.append(
            _OneOffEventSpec(
                name=f"Ramadan cardamom demand ({start.year})",
                event_type=EventType.FESTIVAL_DEMAND,
                description=(
                    f"Ramadan {start.year} window (Hijri Ramadan 1 → "
                    f"Ramadan end, Gregorian {start.isoformat()} to "
                    f"{end.isoformat()}). Middle-East / Gulf demand pulse "
                    "flowing through Indian re-exporters to Nepali "
                    "cardamom farmgate prices."
                ),
                active_start=start,
                active_end=end,
                commodity_scope=[Commodity.LARGE_CARDAMOM.value],
                region_scope="Gulf / Middle-East (via India re-export)",
                source_reference="research/04-forecasting-methodology.md §4 (R-CAR-RAMADAN)",
            )
        )
    return tuple(specs)


# ---------------------------------------------------------------------------
# Seeder
# ---------------------------------------------------------------------------


def _existing_key(row: EventCalendar) -> tuple[str, date, date]:
    """Idempotency key for an EventCalendar row."""
    return (row.name, row.active_start, row.active_end)


def _iter_seed_rows() -> Iterable[tuple[EventCalendar]]:  # pragma: no cover
    # Not used directly; retained for documentation.
    raise NotImplementedError


def seed_events(session: Session, *, mark_active: bool = True) -> dict[str, int]:
    """Insert every seed event into :class:`EventCalendar`.

    Parameters
    ----------
    session:
        Open SQLAlchemy session; the caller commits.
    mark_active:
        If True (default), yearly and Ramadan rows land with
        ``status=ACTIVE``.  Historical shock events always land as
        ``EXPIRED`` regardless (they are only used by the backtest
        agent, never for forward-looking forecasts).

    Returns
    -------
    dict[str, int]
        Counts of newly-inserted rows per cohort:
        ``{'yearly': N, 'ramadan': M, 'historical': K}``.
    """
    existing_keys = {
        _existing_key(row)
        for row in session.execute(select(EventCalendar)).scalars()
    }
    counts = {"yearly": 0, "ramadan": 0, "historical": 0}

    yearly_status = EventStatus.ACTIVE if mark_active else EventStatus.DRAFT
    now = datetime.now(timezone.utc)

    # --- Yearly Gregorian events ---
    for spec in _YEARLY_EVENTS:
        key = (spec.name, spec.active_start, spec.active_end)
        if key in existing_keys:
            continue
        session.add(
            EventCalendar(
                event_type=spec.event_type,
                commodity_scope=list(spec.commodity_scope),
                region_scope=spec.region_scope,
                name=spec.name,
                description=spec.description,
                active_start=spec.active_start,
                active_end=spec.active_end,
                recurrence=RECURRENCE_YEARLY,
                status=yearly_status,
                source_reference=spec.source_reference,
                created_by=_SEED_CREATOR,
                created_at=now,
                updated_at=now,
            )
        )
        existing_keys.add(key)
        counts["yearly"] += 1

    # --- Ramadan (yearly_lunar_hijri, materialised per Gregorian year) ---
    for spec in _build_ramadan_events():
        key = (spec.name, spec.active_start, spec.active_end)
        if key in existing_keys:
            continue
        session.add(
            EventCalendar(
                event_type=spec.event_type,
                commodity_scope=list(spec.commodity_scope),
                region_scope=spec.region_scope,
                name=spec.name,
                description=spec.description,
                active_start=spec.active_start,
                active_end=spec.active_end,
                recurrence=RECURRENCE_YEARLY_LUNAR_HIJRI,
                status=yearly_status,
                source_reference=spec.source_reference,
                created_by=_SEED_CREATOR,
                created_at=now,
                updated_at=now,
            )
        )
        existing_keys.add(key)
        counts["ramadan"] += 1

    # --- One-off historical shocks (always EXPIRED) ---
    for spec in _HISTORICAL_SHOCKS:
        key = (spec.name, spec.active_start, spec.active_end)
        if key in existing_keys:
            continue
        session.add(
            EventCalendar(
                event_type=spec.event_type,
                commodity_scope=list(spec.commodity_scope),
                region_scope=spec.region_scope,
                name=spec.name,
                description=spec.description,
                active_start=spec.active_start,
                active_end=spec.active_end,
                recurrence=RECURRENCE_ONCE,
                status=EventStatus.EXPIRED,
                source_reference=spec.source_reference,
                created_by=_SEED_CREATOR,
                created_at=now,
                updated_at=now,
            )
        )
        existing_keys.add(key)
        counts["historical"] += 1

    session.flush()
    return counts


__all__ = [
    "seed_events",
    "_compute_ramadan_windows",  # exported for tests
]
