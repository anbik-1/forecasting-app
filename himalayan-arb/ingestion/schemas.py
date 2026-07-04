"""Pydantic data contracts for ingestion output.

The :class:`ScrapedPriceFact` DTO is the boundary between the ingestion layer
(P4, this package) and the persistence layer (P2, ``shared.models.PriceFact``).
It is intentionally decoupled: parsers never touch the SQLAlchemy model
directly, and downstream code can validate any producer against this shape.

The model is ``frozen=True`` so once a parser emits a fact it cannot be
mutated by downstream code — any transformation must construct a new instance.
This makes reasoning about idempotent upserts in :func:`ingestion.store.store_facts`
much easier.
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


__all__ = ["ScrapedPriceFact"]
