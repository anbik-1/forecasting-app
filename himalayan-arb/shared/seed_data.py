"""Idempotent seed data for himalayan-arb reference tables.

Two seeders are exposed:

* :func:`seed_grade_taxonomy` — populates :class:`shared.models.GradeTaxonomy`
  with every commodity/grade pair that MVP-Zero needs to describe, using the
  descriptions from ``Journey/07-glossary.md``.
* :func:`seed_sources_registry` — populates :class:`SourceRegistry` with the
  single MVP-Zero data source (Spices Board India daily large-cardamom prices).

Both seeders are *idempotent* — re-running them is a no-op after the first
successful run.  ``SEED_ALL(session)`` runs both in sequence and is the entry
point invoked by ``scripts/bootstrap.py`` and by the integration tests.

No hardcoded URLs escape this module — the Spices Board URL flows through
:class:`shared.config.Config` (``spices_board_daily_url``), consistent with
D-14.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from shared.models import (
    Commodity,
    Grade,
    GradeTaxonomy,
    SourceRegistry,
)


# ---------------------------------------------------------------------------
# Grade taxonomy — canonical descriptions per Journey/07-glossary.md
# ---------------------------------------------------------------------------

# Each tuple: (commodity, grade, display_name, description, typical_price_rank).
# ``typical_price_rank`` = 1 is the *highest*-priced grade for the commodity;
# ``None`` means "unranked" (UNSPECIFIED fallback rows).
_GRADE_TAXONOMY_ROWS: list[tuple[Commodity, Grade, str, str, int | None]] = [
    # -------- Large Cardamom, Nepal-side --------
    (
        Commodity.LARGE_CARDAMOM,
        Grade.BOLD,
        "Bold",
        "Top Nepal-side grade of Large Cardamom (Amomum subulatum). Largest, "
        "ripest, best-quality capsules. Commands the highest price.",
        1,
    ),
    (
        Commodity.LARGE_CARDAMOM,
        Grade.JUMBO_JET,
        "Jumbo Jet (JJ)",
        "Second-tier Nepal-side grade. Large capsules, low moisture (<12%), "
        "tail-cut. Anchor-and-spread rule of thumb: JJ ~= 0.93 * Bold within +/-3%.",
        2,
    ),
    (
        Commodity.LARGE_CARDAMOM,
        Grade.ORDINARY,
        "Ordinary (Chalan Chalti)",
        "Third-tier Nepal-side grade of Large Cardamom. Average / usual quality; "
        "also known as Chalan Chalti in the Nepali trade.",
        3,
    ),
    # -------- Large Cardamom, India-side (Spices Board reports these daily) --------
    (
        Commodity.LARGE_CARDAMOM,
        Grade.BADADANA,
        "Badadana",
        "India-side (Sikkim / Siliguri) grade of Large Cardamom meaning "
        "'large-grain'. Reported daily by Spices Board India.",
        1,
    ),
    (
        Commodity.LARGE_CARDAMOM,
        Grade.CHOTADANA,
        "Chotadana",
        "India-side grade of Large Cardamom meaning 'small-grain'. Also "
        "reported daily by Spices Board India, typically at a lower price "
        "than Badadana.",
        2,
    ),
    # -------- Large Cardamom fallback --------
    (
        Commodity.LARGE_CARDAMOM,
        Grade.UNSPECIFIED,
        "Unspecified",
        "Large Cardamom facts with no grade signal in the source document. "
        "Used for aggregate reports, policy events, and news mentions.",
        None,
    ),
    # -------- Ginger --------
    (
        Commodity.GINGER,
        Grade.FRESH,
        "Fresh (Kacho Aduwa)",
        "Rhizome sold undried. Approximately 75% of Nepal ginger export "
        "volume. More perishable, more volatile prices.",
        1,
    ),
    (
        Commodity.GINGER,
        Grade.DRIED,
        "Dried (Sutho)",
        "Dried ginger. Approximately 25% of Nepal export volume. Less "
        "perishable, more stable prices, higher Ayurveda / pharma demand.",
        2,
    ),
    (
        Commodity.GINGER,
        Grade.UNSPECIFIED,
        "Unspecified",
        "Ginger facts with no form signal (fresh / dried) in the source "
        "document.",
        None,
    ),
    # -------- Broom Grass --------
    (
        Commodity.BROOM_GRASS,
        Grade.UNSPECIFIED,
        "Unspecified",
        "Broom Grass (Amriso / Kucho, Thysanolaena maxima). Grade is not "
        "typically reported for this commodity; almost all facts are "
        "aggregate annual production or export volumes.",
        None,
    ),
]


def seed_grade_taxonomy(session: Session) -> int:
    """Insert missing rows into :class:`GradeTaxonomy`.

    Existing ``(commodity, grade)`` rows are left untouched (idempotent).

    Parameters
    ----------
    session:
        An open SQLAlchemy session.  The caller is responsible for
        committing.

    Returns
    -------
    int
        Number of new rows inserted this call (0 if everything was already
        present).
    """
    existing_pairs = set(
        session.execute(
            select(GradeTaxonomy.commodity, GradeTaxonomy.grade)
        ).all()
    )

    inserted = 0
    for commodity, grade, display_name, description, rank in _GRADE_TAXONOMY_ROWS:
        # `existing_pairs` rows come back as tuples of the enum instances.
        if (commodity, grade) in existing_pairs:
            continue
        session.add(
            GradeTaxonomy(
                commodity=commodity,
                grade=grade,
                display_name=display_name,
                description=description,
                typical_price_rank=rank,
            )
        )
        inserted += 1

    session.flush()
    return inserted


# ---------------------------------------------------------------------------
# Sources registry — all Tier-1/Tier-2 upstreams for Unit 3 expansion.
#
# Every source name is exported so ingestion / scheduler code can look it up
# without duplicating the string literal.
# ---------------------------------------------------------------------------

# Name of the MVP-Zero source; exported so ingestion code can look it up
# without duplicating the string.
SPICES_BOARD_SOURCE_NAME = "Spices Board India — Large Cardamom Daily Prices"
AGMARKNET_SOURCE_NAME = "Agmarknet (data.gov.in) — Ginger Daily Prices"
KATHMANDU_POST_SOURCE_NAME = "Kathmandu Post — RSS Commodity Mentions"
KALIMATI_SOURCE_NAME = "Kalimati Wholesale Market — Ginger Rates"


# Source seed data — kept as tuples so re-runs are deterministic and easy to
# review.  Each tuple:
#   (name, domain, tier, commodity_relevance, poll_frequency_hours)
_SOURCE_SEEDS: tuple[
    tuple[str, str, int, list[str], int], ...
] = (
    (
        SPICES_BOARD_SOURCE_NAME,
        "indianspices.com",
        1,
        [Commodity.LARGE_CARDAMOM.value],
        24,
    ),
    (
        AGMARKNET_SOURCE_NAME,
        "api.data.gov.in",
        1,
        [Commodity.GINGER.value],
        24,
    ),
    (
        KATHMANDU_POST_SOURCE_NAME,
        "kathmandupost.com",
        2,
        [
            Commodity.LARGE_CARDAMOM.value,
            Commodity.GINGER.value,
            Commodity.BROOM_GRASS.value,
        ],
        6,
    ),
    (
        KALIMATI_SOURCE_NAME,
        "kalimati.rate.pipeit.com.np",
        2,
        [Commodity.GINGER.value],
        24,
    ),
)


def seed_sources_registry(session: Session) -> int:
    """Insert the Tier-1/Tier-2 source rows into :class:`SourceRegistry`.

    Idempotent — existing rows keyed by ``name`` are left untouched.

    Parameters
    ----------
    session:
        An open SQLAlchemy session.  The caller is responsible for
        committing.

    Returns
    -------
    int
        Number of new rows inserted (0 if everything was already present).
    """
    inserted = 0
    for name, domain, tier, relevance, poll_hours in _SOURCE_SEEDS:
        exists = session.execute(
            select(SourceRegistry.id).where(SourceRegistry.name == name)
        ).scalar_one_or_none()
        if exists is not None:
            continue
        session.add(
            SourceRegistry(
                name=name,
                domain=domain,
                tier=tier,
                # commodity_relevance stored as JSON list of string values —
                # kept as strings (not enum instances) so the JSON column
                # round-trips cleanly on SQLite and Postgres.
                commodity_relevance=relevance,
                poll_frequency_hours=poll_hours,
                enabled=True,
            )
        )
        inserted += 1

    session.flush()
    return inserted


# ---------------------------------------------------------------------------
# Convenience entry-point
# ---------------------------------------------------------------------------


def SEED_ALL(session: Session) -> dict[str, int]:  # noqa: N802 - intentional public alias
    """Run every seeder in sequence.

    Parameters
    ----------
    session:
        An open SQLAlchemy session.  The caller commits.

    Returns
    -------
    dict[str, int]
        ``{'grade_taxonomy': N, 'sources_registry': M}`` — count of rows
        inserted per seeder in this invocation.
    """
    return {
        "grade_taxonomy": seed_grade_taxonomy(session),
        "sources_registry": seed_sources_registry(session),
    }


__all__ = [
    "seed_grade_taxonomy",
    "seed_sources_registry",
    "SEED_ALL",
    "SPICES_BOARD_SOURCE_NAME",
    "AGMARKNET_SOURCE_NAME",
    "KATHMANDU_POST_SOURCE_NAME",
    "KALIMATI_SOURCE_NAME",
]
