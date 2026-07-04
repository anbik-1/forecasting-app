"""Public API for the ingestion layer (P4).

Downstream code (P5 dashboard, ``scripts/run_ingestion.py``) should import
from this module rather than reaching into submodules directly:

    from ingestion import (
        ScrapedPriceFact,
        fetch_spices_board,
        parse_spices_board_html,
        store_facts,
    )

Currently only one source is wired (Spices Board India daily prices).
Additional sources (Agmarknet expansion, LLM-extracted news) will land as
sibling modules and be re-exported here.
"""

from ingestion.schemas import ScrapedPriceFact
from ingestion.spices_board import (
    RATE_LIMIT_KEY,
    fetch_spices_board,
    parse_spices_board_html,
)
from ingestion.store import store_facts

__all__ = [
    "ScrapedPriceFact",
    "fetch_spices_board",
    "parse_spices_board_html",
    "store_facts",
    "RATE_LIMIT_KEY",
]
