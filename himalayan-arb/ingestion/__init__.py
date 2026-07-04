"""Public API for the ingestion layer (P4).

Downstream code (P5 dashboard, ``scripts/run_ingestion.py``, worker daemon)
should import from this module rather than reaching into submodules directly.

Every source module follows the same pattern:
    * ``fetch_*``  — async HTTP call, honours retry/backoff/UA/rate-limit.
    * ``parse_*``  — sync pure function on already-fetched bytes/JSON.
    * ``fetch_and_*`` — one-shot convenience.
    * ``RATE_LIMIT_KEY``, ``SOURCE_TIER`` — module-level constants.

Sources
-------
* ``spices_board``   — Spices Board India daily large-cardamom prices (Tier 1)
* ``agmarknet``      — data.gov.in Agmarknet ginger prices (Tier 1)
* ``kathmandu_post`` — Kathmandu Post RSS commodity news mentions (Tier 2)
* ``kalimati``       — Kalimati Kathmandu wholesale ginger prices (Tier 2)
"""

from ingestion.schemas import ArticleClaim, ScrapedPriceFact
from ingestion.spices_board import (
    RATE_LIMIT_KEY,
    fetch_spices_board,
    parse_spices_board_html,
)
from ingestion.store import store_articles, store_facts

__all__ = [
    "ScrapedPriceFact",
    "ArticleClaim",
    "fetch_spices_board",
    "parse_spices_board_html",
    "store_facts",
    "store_articles",
    "RATE_LIMIT_KEY",
]
