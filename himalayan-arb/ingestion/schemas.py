"""Pydantic data contracts for ingestion output.

Two DTOs cross the boundary between the ingestion layer (P4) and downstream
consumers:

* :class:`ScrapedPriceFact` — a single (commodity, grade, market) price
  observation.  Bound for ``shared.models.PriceFact``.  Produced by
  structured-data scrapers (Spices Board, Agmarknet, Kalimati).

* :class:`ArticleClaim` — a news / RSS entry mentioning a tracked commodity.
  Bound for ``shared.models.Article``.  Produced by feed scrapers
  (Kathmandu Post today; more later).  DOES NOT contain a numeric price —
  it is a *claim candidate* awaiting Unit 4 LLM extraction (Sprint 3).

Both models are ``frozen=True`` so once a parser emits a record it cannot be
mutated by downstream code — any transformation must construct a new
instance.  This makes reasoning about idempotent upserts in
:mod:`ingestion.store` much easier.
"""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ScrapedPriceFact(BaseModel):
    """A single commodity/grade/market price observation from any source.

    Mirrors the ``price_facts`` table shape (owned by P2). Deliberately
    source-agnostic: Spices Board (Tier 1) is the only producer today, but
    the same DTO will serve Agmarknet (Tier 1/2, planned Unit 3 expansion)
    and Anthropic-extracted facts (Tier 3, planned Unit 4).
    """

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    commodity: str = Field(
        ...,
        description="Canonical commodity slug. MVP-Zero: always 'large_cardamom'.",
    )
    grade: str = Field(
        ...,
        description="Canonical grade slug: 'badadana' | 'chotadana' | 'unspecified'.",
    )
    form: str | None = Field(
        default=None,
        description="Post-processing form (e.g. 'dried', 'green'). None for cardamom.",
    )
    value_numeric: float = Field(
        ...,
        gt=0,
        description="Observed price. MUST be >0 — parsers never emit sentinel values.",
    )
    unit: str = Field(
        ...,
        description="Price unit, e.g. 'INR/kg'. Never abbreviated silently.",
    )
    location: str = Field(
        ...,
        description="Market / auction centre name, lowercased canonical slug.",
    )
    event_date: date = Field(
        ...,
        description="The trading date this price applies to (NOT the fetch date).",
    )
    fetch_datetime: datetime = Field(
        ...,
        description="UTC timestamp when the source was fetched. Timezone-aware.",
    )
    source_url: str = Field(
        ...,
        description="Exact URL the HTML was fetched from (attribution / audit).",
    )
    source_tier: int = Field(
        ...,
        ge=1,
        le=3,
        description="Source reliability tier (1 = primary official, 3 = LLM-extracted).",
    )
    confidence: str = Field(
        default="high",
        description="Confidence label: 'high' | 'medium' | 'low'.",
    )
    extraction_note: str | None = Field(
        default=None,
        description=(
            "Free-form annotation from the parser (row index, fallback flags, "
            "unusual conditions). Useful for downstream QA. Never contains secrets."
        ),
    )


__all__ = ["ScrapedPriceFact", "ArticleClaim"]


class ArticleClaim(BaseModel):
    """A news / RSS entry that mentions a tracked commodity.

    Emitted by feed scrapers such as :mod:`ingestion.kathmandu_post`.
    Contains *no* extracted numeric fact — only enough metadata for Unit 4's
    LLM extractor to decide what (if anything) to pull out of the article.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    source_url: str = Field(
        ...,
        description="Canonical article URL. Doubles as a dedupe key.",
    )
    title: str = Field(
        ...,
        min_length=1,
        description="Article title / RSS <title>. Required.",
    )
    summary: str | None = Field(
        default=None,
        description="Article summary / RSS <description>. May be empty.",
    )
    published_date: datetime | None = Field(
        default=None,
        description=(
            "Published timestamp as reported by the feed (UTC, tz-aware). "
            "May be None if the feed omits a date."
        ),
    )
    matched_keywords: list[str] = Field(
        default_factory=list,
        description=(
            "Ingestion-filter keywords that matched in title/summary. "
            "Non-empty by construction — filters never emit unmatched rows."
        ),
    )
    raw_text_hash: str = Field(
        ...,
        min_length=64,
        max_length=64,
        description="Lowercase sha256 hex of title+summary (secondary dedupe key).",
    )
    fetched_at: datetime = Field(
        ...,
        description="UTC timestamp when the feed was fetched. Timezone-aware.",
    )
    source_name: str = Field(
        ...,
        description="Human-readable source name for audit (e.g. 'kathmandu_post').",
    )
