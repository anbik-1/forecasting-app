"""U4 LLM Extraction Agent (LangGraph orchestrated).

The agent decomposes extraction into four explicit stages, each a LangGraph
node so operators can inspect intermediate state:

1. ``disambiguate``     — Amomum (Nepal) vs Elettaria (Kerala) — rules-first,
                          LLM fallback when the article is ambiguous.
2. ``extract_prices``   — LLM-only structured extraction of facts.  Uses
                          ``.with_structured_output`` on the real client;
                          MockAnthropicClient returns a schema default in
                          tests / demos.
3. ``normalize_grades`` — Pure Python: raw grade strings → canonical enum.
4. ``assign_confidence``— Pure Python: source tier + is_official_source →
                          low / medium / high confidence.

All Anthropic calls go through :class:`shared.llm_client.LLMClient` — never
directly.  This module is safe to import even when langchain-anthropic is
not installed (only :class:`RealAnthropicClient` imports it, and that
happens lazily inside the client itself).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import TypedDict

from langgraph.graph import END, StateGraph

from extraction.prompts import (
    DISAMBIGUATION_SYSTEM_PROMPT,
    EXTRACTION_SYSTEM_PROMPT,
    PROMPT_VERSION,
    build_disambiguation_user_prompt,
    build_extraction_user_prompt,
)
from extraction.schemas import (
    ArticleClaim,
    ExtractionResult,
    LLMDisambiguation,
    LLMExtractedFact,
    LLMExtractionBatch,
    OUT_OF_SCOPE_ELETTARIA,
    OUT_OF_SCOPE_UNRELATED,
)
from ingestion.schemas import ScrapedPriceFact
from shared.llm_client import LLMClient
from shared.logging import get_logger

_log = get_logger(__name__)

# --------------------------------------------------------------------------- #
# Deterministic rule-based disambiguation cues.  These fire BEFORE the LLM so
# obvious cases don't burn a Claude call.
#
# Cues are matched with word boundaries so that e.g. 'amomum' does NOT
# accidentally match inside 'cardamomum' (the Elettaria species-name).
# --------------------------------------------------------------------------- #

AMOMUM_CUES: frozenset[str] = frozenset(
    {
        "large cardamom",
        "alaichi",
        "amomum subulatum",
        "black cardamom",
        "nepal",
        "sikkim",
        "bhutan",
        "ilam",
        "panchthar",
        "taplejung",
        "sankhuwasabha",
        "singtam",
        "gangtok",
        "siliguri",
        "flcen",
        "kakarbhitta",
        "panitanki",
        "birtamod",
        "bada dana",
        "badadana",
        "chota dana",
        "chotadana",
        "jumbo jet",
    }
)

ELETTARIA_CUES: frozenset[str] = frozenset(
    {
        "small cardamom",
        "green cardamom",
        "elettaria",
        "chhoti elaichi",
        "kerala",
        "idukki",
        "kumily",
        "bodinayakanur",
        "guatemala",
        "8mm",
        "7mm",
        "extra bold",
    }
)


def _find_cues(text: str, cues: frozenset[str]) -> list[str]:
    """Return the subset of ``cues`` that appear in ``text`` with word boundaries.

    Case-insensitive.  Word-boundary matching prevents spurious substring hits
    (e.g. 'amomum' would otherwise match inside 'cardamomum').
    """
    lowered = text.lower()
    hits: list[str] = []
    for cue in cues:
        # ``\b`` in Python's ``re`` treats spaces and non-word chars as
        # boundaries, so multi-word cues like 'large cardamom' work fine.
        pattern = r"\b" + re.escape(cue) + r"\b"
        if re.search(pattern, lowered):
            hits.append(cue)
    return hits


def _rule_disambiguate(text: str) -> LLMDisambiguation | None:
    """Return a disambiguation *iff* the rules give a clear answer.

    Both-clusters-present → return None so the LLM can weigh the cues.
    """
    amomum_hits = _find_cues(text, AMOMUM_CUES)
    elettaria_hits = _find_cues(text, ELETTARIA_CUES)

    if amomum_hits and not elettaria_hits:
        return LLMDisambiguation(
            species="amomum",
            rationale=f"Rule match: {', '.join(sorted(amomum_hits)[:3])}",
            confidence="high",
        )
    if elettaria_hits and not amomum_hits:
        return LLMDisambiguation(
            species="elettaria",
            rationale=f"Rule match: {', '.join(sorted(elettaria_hits)[:3])}",
            confidence="high",
        )
    if not amomum_hits and not elettaria_hits:
        return LLMDisambiguation(
            species="unknown",
            rationale="No amomum/elettaria cues present.",
            confidence="high",
        )
    # Both clusters present — needs the LLM.
    return None


# --------------------------------------------------------------------------- #
# Grade normalization
# --------------------------------------------------------------------------- #

_GRADE_MAP: dict[str, str] = {
    # Nepal-side
    "bold": "bold",
    "jumbo jet": "jumbo_jet",
    "jumbojet": "jumbo_jet",
    "jumbo-jet": "jumbo_jet",
    "jj": "jumbo_jet",
    "ordinary": "ordinary",
    "chalti": "ordinary",
    "chalan chalti": "ordinary",
    "chalanchalti": "ordinary",
    # India-side
    "badadana": "badadana",
    "bada dana": "badadana",
    "bada-dana": "badadana",
    "chotadana": "chotadana",
    "chota dana": "chotadana",
    "chota-dana": "chotadana",
    # Fallback
    "unspecified": "unspecified",
    "": "unspecified",
}


def normalize_grade(raw: str) -> tuple[str, str | None]:
    """Return ``(canonical_grade, note)``.

    ``note`` is non-None when the mapping was inexact and downstream QA
    should see the original string.
    """
    stripped = (raw or "").strip().lower()
    if stripped in _GRADE_MAP:
        return _GRADE_MAP[stripped], None
    # Loose token search for compound strings like "bold cardamom (top grade)".
    for key, value in _GRADE_MAP.items():
        if key and key in stripped:
            return value, f"grade_normalized_via_substring:{raw!r}"
    return "unspecified", f"grade_unknown:{raw!r}"


# --------------------------------------------------------------------------- #
# Confidence assignment
# --------------------------------------------------------------------------- #


def assign_confidence(source_tier: int, is_official: bool, claim_type: str) -> str:
    """Return ``'high' | 'medium' | 'low'`` for a given (tier, is_official).

    * Tier-1 source OR explicit official-body attribution → high.
    * Tier-2 or trader-quote language                     → medium.
    * Tier-3+ or purely qualitative unverified            → low.
    """
    if is_official or source_tier == 1:
        return "high"
    if source_tier <= 3 and claim_type in {"price", "volume"}:
        return "medium"
    if claim_type == "policy_event":
        return "medium" if source_tier <= 3 else "low"
    return "low"


# --------------------------------------------------------------------------- #
# LangGraph state
# --------------------------------------------------------------------------- #


class ExtractionState(TypedDict, total=False):
    """Mutable state threaded through the extraction graph."""

    article: ArticleClaim
    disambiguation: LLMDisambiguation
    llm_batch: LLMExtractionBatch
    scraped_facts: list[ScrapedPriceFact]
    is_out_of_scope: bool
    out_of_scope_reason: str | None


# --------------------------------------------------------------------------- #
# Agent
# --------------------------------------------------------------------------- #


class ExtractionAgent:
    """Extract structured price facts from a news article.

    Parameters
    ----------
    llm_client:
        Concrete :class:`shared.llm_client.LLMClient` implementation.
        In production this is :class:`RealAnthropicClient`; in tests it's
        :class:`MockAnthropicClient` with canned responses registered via
        :func:`hash_prompt(system, user)`.

    Example
    -------
    >>> from shared.llm_client import MockAnthropicClient
    >>> agent = ExtractionAgent(llm_client=MockAnthropicClient())
    >>> # await agent.extract_from_article(article_claim)
    """

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm_client = llm_client
        self._graph = self._build_graph()

    # ------------------------------------------------------------------ nodes

    async def _node_disambiguate(self, state: ExtractionState) -> ExtractionState:
        article = state["article"]
        text = f"{article.title}\n\n{article.body}"
        rules_answer = _rule_disambiguate(text)
        if rules_answer is not None:
            _log.info(
                "extraction.disambiguate.rules",
                article_id=article.id,
                species=rules_answer.species,
            )
            state["disambiguation"] = rules_answer
        else:
            user_prompt = build_disambiguation_user_prompt(
                article.title, article.body
            )
            answer = await self.llm_client.complete_structured(
                system=DISAMBIGUATION_SYSTEM_PROMPT,
                user=user_prompt,
                output_schema=LLMDisambiguation,
                purpose="extraction.disambiguate",
            )
            state["disambiguation"] = answer
            _log.info(
                "extraction.disambiguate.llm",
                article_id=article.id,
                species=answer.species,
            )

        disambig = state["disambiguation"]
        if disambig.species == "elettaria":
            state["is_out_of_scope"] = True
            state["out_of_scope_reason"] = OUT_OF_SCOPE_ELETTARIA
        elif disambig.species == "unknown":
            state["is_out_of_scope"] = True
            state["out_of_scope_reason"] = OUT_OF_SCOPE_UNRELATED
        else:  # 'amomum'
            state["is_out_of_scope"] = False
            state["out_of_scope_reason"] = None
        return state

    async def _node_extract_prices(
        self, state: ExtractionState
    ) -> ExtractionState:
        article = state["article"]
        user_prompt = build_extraction_user_prompt(
            article.title, article.body, list(article.matched_keywords)
        )
        batch = await self.llm_client.complete_structured(
            system=EXTRACTION_SYSTEM_PROMPT,
            user=user_prompt,
            output_schema=LLMExtractionBatch,
            purpose="extraction.extract_prices",
        )
        state["llm_batch"] = batch
        _log.info(
            "extraction.extract_prices",
            article_id=article.id,
            n_facts=len(batch.facts),
        )
        return state

    async def _node_normalize_grades(
        self, state: ExtractionState
    ) -> ExtractionState:
        # Pure Python — no LLM.
        # Convert LLMExtractedFact → ScrapedPriceFact, filtering fabricated
        # numbers and normalising grades.
        article = state["article"]
        batch: LLMExtractionBatch = state.get("llm_batch") or LLMExtractionBatch()
        scraped: list[ScrapedPriceFact] = []
        for fact in batch.facts:
            grade, grade_note = normalize_grade(fact.grade_raw)
            note_parts: list[str] = []
            if grade_note:
                note_parts.append(grade_note)
            if fact.quote:
                note_parts.append(f"quote={fact.quote[:200]!r}")
            if batch.notes:
                note_parts.append(f"batch_notes={batch.notes[:200]!r}")

            # Rule 1 enforcement: NEVER fabricate a number.  If the LLM
            # emitted a numeric fact with claim_type='price'/'volume' but
            # no value, coerce it to a policy_event with value_numeric=None
            # so ingestion.store never sees a phantom row.
            claim_type = fact.claim_type
            value = fact.value_numeric
            if value is None and claim_type in {"price", "volume", "production_estimate"}:
                # Downgrade to qualitative policy_event; safer than dropping.
                claim_type = "policy_event"
                note_parts.append("downgraded_to_policy_event:no_numeric")
            # Conversely, if there IS a number, keep the original claim type.

            # ScrapedPriceFact requires value_numeric>0 — skip pure qualitative
            # rows since the DTO can't represent them.  We log so operators
            # can see them in the extraction_note pipeline downstream via
            # llm_batch.notes.  A future schema extension will allow
            # qualitative rows through.
            if value is None:
                _log.info(
                    "extraction.normalize.qualitative_dropped",
                    article_id=article.id,
                    grade_raw=fact.grade_raw,
                    quote=fact.quote[:80],
                )
                continue
            if value <= 0:
                _log.warning(
                    "extraction.normalize.non_positive_value_dropped",
                    article_id=article.id,
                    value=value,
                )
                continue

            confidence = assign_confidence(
                source_tier=article.source_tier,
                is_official=fact.is_official_source,
                claim_type=claim_type,
            )

            # Event date defaults to article publication when missing —
            # documented as an approximation via extraction_note.
            event_date = fact.event_date
            if event_date is None:
                event_date = (
                    article.published_date
                    or article.fetch_datetime.date()
                )
                note_parts.append("event_date_defaulted_to_publication")

            unit = (fact.unit or "").strip() or "unspecified"
            location = (fact.location or "").strip().lower() or "unspecified"

            scraped.append(
                ScrapedPriceFact(
                    commodity="large_cardamom",
                    grade=grade,
                    form=None,
                    value_numeric=float(value),
                    unit=unit,
                    location=location,
                    event_date=event_date,
                    fetch_datetime=article.fetch_datetime,
                    source_url=article.source_url,
                    # Tier 3 = LLM-extracted (per ScrapedPriceFact contract:
                    # source_tier is capped at 3 for LLM output).
                    source_tier=3,
                    confidence=confidence,
                    extraction_note=" | ".join(note_parts) or None,
                )
            )
        state["scraped_facts"] = scraped
        _log.info(
            "extraction.normalize_grades",
            article_id=article.id,
            n_scraped=len(scraped),
        )
        return state

    async def _node_assign_confidence(
        self, state: ExtractionState
    ) -> ExtractionState:
        # Confidence is already set inside normalize_grades because it depends
        # on the per-fact ``is_official_source`` flag.  This node exists as a
        # named checkpoint in the graph for observability + future policy
        # tweaks (e.g. downgrading confidence for stale event_dates).
        _log.info(
            "extraction.assign_confidence",
            article_id=state["article"].id,
            n_facts=len(state.get("scraped_facts") or []),
        )
        return state

    # -------------------------------------------------------------- routing

    def _route_after_disambiguate(self, state: ExtractionState) -> str:
        """Route to ``extract_prices`` iff the article is in scope."""
        if state.get("is_out_of_scope"):
            return END
        return "extract_prices"

    def _build_graph(self):  # noqa: ANN201 - runtime graph object
        graph: StateGraph = StateGraph(ExtractionState)
        graph.add_node("disambiguate", self._node_disambiguate)
        graph.add_node("extract_prices", self._node_extract_prices)
        graph.add_node("normalize_grades", self._node_normalize_grades)
        graph.add_node("assign_confidence", self._node_assign_confidence)

        graph.set_entry_point("disambiguate")
        graph.add_conditional_edges(
            "disambiguate",
            self._route_after_disambiguate,
            {"extract_prices": "extract_prices", END: END},
        )
        graph.add_edge("extract_prices", "normalize_grades")
        graph.add_edge("normalize_grades", "assign_confidence")
        graph.add_edge("assign_confidence", END)
        return graph.compile()

    # -------------------------------------------------------------- public

    async def extract_from_article(
        self, article: ArticleClaim
    ) -> ExtractionResult:
        """Run the extraction graph over ``article`` and return the result."""
        initial: ExtractionState = {"article": article}
        final: ExtractionState = await self._graph.ainvoke(initial)  # type: ignore[assignment]
        facts = list(final.get("scraped_facts") or [])
        is_oos = bool(final.get("is_out_of_scope"))
        return ExtractionResult(
            facts=facts,
            article_id=article.id,
            is_out_of_scope=is_oos,
            out_of_scope_reason=final.get("out_of_scope_reason"),
            model_version=PROMPT_VERSION,
            disambiguation=final.get("disambiguation"),
        )


__all__ = [
    "AMOMUM_CUES",
    "ELETTARIA_CUES",
    "ExtractionAgent",
    "assign_confidence",
    "normalize_grade",
]


# Silence unused import warning — datetime kept for future features.
_ = datetime, UTC
