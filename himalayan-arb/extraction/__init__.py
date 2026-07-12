"""U4 LLM Extraction Agent — public API.

Downstream code (scripts, dashboard, tests) should import from this module
rather than reaching into submodules directly::

    from extraction import (
        ExtractionAgent,
        ExtractionResult,
        ArticleClaim,
        process_pending_articles,
    )
"""

from extraction.agent import ExtractionAgent
from extraction.schemas import (
    ArticleClaim,
    ExtractionResult,
    ExtractionRunSummary,
    LLMDisambiguation,
    LLMExtractedFact,
    LLMExtractionBatch,
)
from extraction.service import process_pending_articles

__all__ = [
    "ArticleClaim",
    "ExtractionAgent",
    "ExtractionResult",
    "ExtractionRunSummary",
    "LLMDisambiguation",
    "LLMExtractedFact",
    "LLMExtractionBatch",
    "process_pending_articles",
]
