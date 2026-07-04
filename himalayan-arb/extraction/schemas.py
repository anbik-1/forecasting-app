"""Pydantic schemas for the U4 LLM Extraction Agent.

Three groups of models:

1. **Input DTOs** — :class:`ArticleClaim` is what the agent consumes.  It's a
   thin projection of :class:`shared.models.Article` decoupled from the ORM
   so the agent can be tested without a database.
2. **LLM outputs** — :class:`LLMDisambiguation`, :class:`LLMExtractedFact`,
   :class:`LLMExtractionBatch` are the Pydantic schemas passed to
   :meth:`shared.llm_client.LLMClient.complete_structured`.  Each includes
   ``model_config`` allowing the LLM to omit optional fields.
3. **Result DTO** — :class:`ExtractionResult` is the agent's final output,
   plus :class:`ExtractionRunSummary` used by the batch service.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Canonical vocabularies (kept in one place so prompts and post-processing stay
# in sync).
# ---------------------------------------------------------------------------

CANONICAL_GRADES: tuple[str, ...] = (
    "bold",
    "jumbo_jet",
    "ordinary",
    "badadana",
    "chotadana",
    "unspecified",
)

CLAIM_TYPES: tuple[str, ...] = (
    "price",
    "volume",
    "policy_event",
    "production_estimate",
)

OUT_OF_SCOPE_ELETTARIA = "out_of_scope_elettaria"
OUT_OF_SCOPE_UNRELATED = "out_of_scope_unrelated"


# ---------------------------------------------------------------------------
# Input DTO
# ---------------------------------------------------------------------------


class ArticleClaim(BaseModel):
    """A news article awaiting LLM extraction.

    Deliberately decoupled from :class:`shared.models.Article` so the agent
    can be tested with synthetic inputs.  ``id`` is the article's DB primary
    key when known (may be omitted for ad-hoc extraction calls).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: int | None = Field(
        default=None,
        description="Article DB id.  None for ad-hoc extraction (tests, CLI).",
    )
    title: str = Field(..., description="Article title / RSS <title>.")
    body: str = Field(
        ...,
        description="Article body / summary text passed to the LLM verbatim.",
    )
    source_url: str = Field(..., description="Canonical article URL.")
    published_date: date | None = Field(
        default=None,
        description="Publication date reported by the feed. NULL if unknown.",
    )
    fetch_datetime: datetime = Field(
        ...,
        description="When we fetched the article (UTC, tz-aware).",
    )
    matched_keywords: list[str] = Field(
        default_factory=list,
        description="Commodity keywords the ingestion filter matched.",
    )
    source_tier: int = Field(
        default=3,
        ge=1,
        le=5,
        description=(
            "Source reliability tier of the *article's publisher* "
            "(1 = official statement, 3 = news wire, 5 = blog / rumour)."
        ),
    )


# ---------------------------------------------------------------------------
# LLM output schemas
# ---------------------------------------------------------------------------


class LLMDisambiguation(BaseModel):
    """Result of the disambiguation node.

    ``species`` is the canonical determination.  ``rationale`` lets tests /
    audits see *why* the model made that call.
    """

    model_config = ConfigDict(extra="ignore")

    species: Literal["amomum", "elettaria", "unknown"] = Field(
        default="unknown",
        description=(
            "'amomum' = Nepal large cardamom (in scope); "
            "'elettaria' = Kerala/Guatemala green cardamom (out of scope); "
            "'unknown' when neither is clearly established."
        ),
    )
    rationale: str = Field(
        default="",
        description="Short prose explanation citing which cue(s) drove the call.",
    )
    confidence: Literal["low", "medium", "high"] = Field(default="low")


class LLMExtractedFact(BaseModel):
    """A single fact extracted from an article by the LLM.

    Deliberately permissive on ``grade`` — the raw string is post-processed
    by the ``normalize_grades`` node.  ``value_numeric`` is nullable because
    an article may only make a qualitative claim ("prices rose sharply") in
    which case we emit a ``policy_event`` row with no number attached (never
    a fabricated one).
    """

    model_config = ConfigDict(extra="ignore")

    claim_type: Literal[
        "price", "volume", "policy_event", "production_estimate"
    ] = Field(default="price")
    grade_raw: str = Field(
        default="unspecified",
        description="Grade string as the article wrote it (before normalization).",
    )
    value_numeric: float | None = Field(
        default=None,
        description=(
            "Numeric value if the article states an explicit figure. "
            "MUST be NULL when the article is qualitative. "
            "NEVER fabricate a number."
        ),
    )
    unit: str | None = Field(
        default=None,
        description="Unit of value_numeric, e.g. 'INR/kg', 'NPR/kg', 'tonnes'.",
    )
    location: str | None = Field(
        default=None,
        description="Market / district / auction centre named by the article.",
    )
    event_date: date | None = Field(
        default=None,
        description=(
            "Date the fact is *about* (not the fetch date). May be NULL when "
            "the article does not date the event."
        ),
    )
    quote: str = Field(
        default="",
        description="Short verbatim snippet from the article supporting this fact.",
    )
    is_official_source: bool = Field(
        default=False,
        description=(
            "True when the article attributes the fact to an official body "
            "(Spices Board, DGFT, FLCEN, ministry, customs)."
        ),
    )


class LLMExtractionBatch(BaseModel):
    """Batch of facts extracted from a single article."""

    model_config = ConfigDict(extra="ignore")

    facts: list[LLMExtractedFact] = Field(
        default_factory=list,
        description="Zero or more facts.  Empty is a valid answer.",
    )
    notes: str = Field(
        default="",
        description="Overall extraction notes (edge cases, uncertainties).",
    )


# ---------------------------------------------------------------------------
# Final agent output
# ---------------------------------------------------------------------------


class ExtractionResult(BaseModel):
    """Final output of :meth:`ExtractionAgent.extract_from_article`.

    ``facts`` is the list of :class:`ingestion.schemas.ScrapedPriceFact` rows
    ready for :func:`ingestion.store.store_facts`.  When the article is out
    of scope (Elettaria / unrelated), ``facts`` is empty and
    ``is_out_of_scope`` is True.
    """

    model_config = ConfigDict(frozen=True)

    facts: list = Field(
        default_factory=list,
        description="ScrapedPriceFact instances ready for persistence.",
    )
    article_id: int | None = Field(default=None)
    is_out_of_scope: bool = Field(default=False)
    out_of_scope_reason: str | None = Field(default=None)
    model_version: str = Field(
        default="extract-v0.1",
        description="Prompt+agent version tag; bump on any semantic change.",
    )
    disambiguation: LLMDisambiguation | None = Field(default=None)


class ExtractionRunSummary(BaseModel):
    """Summary returned by :func:`extraction.service.process_pending_articles`."""

    model_config = ConfigDict(frozen=True)

    articles_scanned: int = 0
    articles_processed: int = 0
    articles_out_of_scope: int = 0
    articles_failed: int = 0
    facts_inserted: int = 0
    facts_skipped: int = 0


__all__ = [
    "CANONICAL_GRADES",
    "CLAIM_TYPES",
    "OUT_OF_SCOPE_ELETTARIA",
    "OUT_OF_SCOPE_UNRELATED",
    "ArticleClaim",
    "ExtractionResult",
    "ExtractionRunSummary",
    "LLMDisambiguation",
    "LLMExtractedFact",
    "LLMExtractionBatch",
]
