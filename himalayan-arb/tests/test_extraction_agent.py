"""Unit tests for the U4 LLM Extraction Agent.

Every test uses :class:`MockAnthropicClient` — no ``ANTHROPIC_API_KEY``
required.  Canned responses are keyed by ``hash_prompt(system, user)`` so
tests are deterministic and independent of prompt-text drift within the same
prompt version.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from extraction.agent import (
    AMOMUM_CUES,
    ELETTARIA_CUES,
    ExtractionAgent,
    assign_confidence,
    normalize_grade,
)
from extraction.prompts import (
    DISAMBIGUATION_SYSTEM_PROMPT,
    EXTRACTION_SYSTEM_PROMPT,
    build_disambiguation_user_prompt,
    build_extraction_user_prompt,
)
from extraction.schemas import (
    OUT_OF_SCOPE_ELETTARIA,
    OUT_OF_SCOPE_UNRELATED,
    ArticleClaim,
    LLMDisambiguation,
    LLMExtractedFact,
    LLMExtractionBatch,
)
from extraction.service import process_pending_articles
from shared.llm_client import MockAnthropicClient, hash_prompt
from shared.models import Article, Base, PriceFact


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #

FETCH_DT = datetime(2026, 7, 4, 6, 30, tzinfo=UTC)


def _make_article(
    *,
    title: str,
    body: str,
    article_id: int | None = 1,
    matched: list[str] | None = None,
    source_tier: int = 3,
) -> ArticleClaim:
    return ArticleClaim(
        id=article_id,
        title=title,
        body=body,
        source_url=f"https://kathmandupost.com/article-{article_id or 0}",
        published_date=date(2026, 7, 3),
        fetch_datetime=FETCH_DT,
        matched_keywords=matched or ["cardamom"],
        source_tier=source_tier,
    )


def _register_extraction_response(
    client: MockAnthropicClient,
    *,
    article: ArticleClaim,
    facts: list[LLMExtractedFact],
    notes: str = "",
) -> None:
    """Register a canned LLMExtractionBatch response for the given article."""
    system = EXTRACTION_SYSTEM_PROMPT
    user = build_extraction_user_prompt(
        article.title, article.body, list(article.matched_keywords)
    )
    client.register_response(
        system=system,
        user=user,
        response=LLMExtractionBatch(facts=facts, notes=notes),
    )


# --------------------------------------------------------------------------- #
# Node-level unit tests                                                        #
# --------------------------------------------------------------------------- #


def test_normalize_grade_maps_variants() -> None:
    for raw in ["JJ", "jj", "Jumbo Jet", "jumbo jet", "JumboJet"]:
        grade, _ = normalize_grade(raw)
        assert grade == "jumbo_jet", f"failed for {raw!r}"

    assert normalize_grade("Bold")[0] == "bold"
    assert normalize_grade("BOLD")[0] == "bold"
    assert normalize_grade("Ordinary")[0] == "ordinary"
    assert normalize_grade("Chalti")[0] == "ordinary"
    assert normalize_grade("bada dana")[0] == "badadana"
    assert normalize_grade("Badadana")[0] == "badadana"
    assert normalize_grade("Chota Dana")[0] == "chotadana"
    assert normalize_grade("chotadana")[0] == "chotadana"

    # Unknown → 'unspecified' + note so QA sees it.
    grade, note = normalize_grade("mystery-grade")
    assert grade == "unspecified"
    assert note is not None and "grade_unknown" in note


def test_assign_confidence_high_for_official() -> None:
    """Spices Board / DGFT / etc. → high regardless of source tier."""
    assert assign_confidence(source_tier=3, is_official=True, claim_type="price") == "high"
    # Tier-1 without official flag also counts as high.
    assert assign_confidence(source_tier=1, is_official=False, claim_type="price") == "high"
    # Tier-3 unverified trader price → medium.
    assert (
        assign_confidence(source_tier=3, is_official=False, claim_type="price")
        == "medium"
    )
    # Tier-5 policy event → low.
    assert (
        assign_confidence(source_tier=5, is_official=False, claim_type="policy_event")
        == "low"
    )


def test_amomum_and_elettaria_cues_are_disjoint() -> None:
    # Sanity: the two cue sets shouldn't overlap.
    assert not (AMOMUM_CUES & ELETTARIA_CUES)


# --------------------------------------------------------------------------- #
# End-to-end agent tests (using MockAnthropicClient)                           #
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_extract_from_article_with_amomum_snippet() -> None:
    """Nepal-cued article → canned facts → pipeline emits normalized ScrapedPriceFacts."""
    article = _make_article(
        title="Nepal large cardamom prices climb in Ilam",
        body=(
            "Bold-grade large cardamom (Amomum subulatum) at Ilam auction "
            "fetched Rs 2,600/kg on Tuesday, per traders at the Birtamod "
            "wholesale market. Spices Board of India reported similar "
            "strength on the Singtam side."
        ),
        article_id=101,
        matched=["cardamom", "large cardamom"],
    )
    client = MockAnthropicClient()
    _register_extraction_response(
        client,
        article=article,
        facts=[
            LLMExtractedFact(
                claim_type="price",
                grade_raw="Bold",
                value_numeric=2600.0,
                unit="NPR/kg",
                location="Ilam",
                event_date=date(2026, 7, 3),
                quote="Bold-grade large cardamom ... Rs 2,600/kg on Tuesday",
                is_official_source=True,
            )
        ],
    )
    agent = ExtractionAgent(llm_client=client)

    result = await agent.extract_from_article(article)

    assert result.is_out_of_scope is False
    assert result.article_id == 101
    assert result.disambiguation is not None
    assert result.disambiguation.species == "amomum"
    assert len(result.facts) == 1

    fact = result.facts[0]
    assert fact.commodity == "large_cardamom"
    assert fact.grade == "bold"
    assert fact.value_numeric == pytest.approx(2600.0)
    assert fact.unit == "NPR/kg"
    assert fact.location == "ilam"
    assert fact.event_date == date(2026, 7, 3)
    assert fact.source_tier == 3
    assert fact.confidence == "high"  # is_official_source=True → high
    assert fact.source_url == article.source_url


@pytest.mark.asyncio
async def test_disambiguation_rejects_elettaria_article() -> None:
    """A Kerala green-cardamom article is rejected before extraction runs."""
    article = _make_article(
        title="Kerala green cardamom auction ends flat at Kumily",
        body=(
            "Green cardamom (Elettaria cardamomum) prices at the Kumily "
            "auction house in Idukki, Kerala averaged Rs 1,780/kg on "
            "Monday. Guatemala arrivals remained steady."
        ),
        article_id=202,
        matched=["cardamom"],
    )
    client = MockAnthropicClient()
    # Deliberately do NOT register a batch response; the rule-based
    # disambiguation should short-circuit before we hit an LLM call.
    agent = ExtractionAgent(llm_client=client)

    result = await agent.extract_from_article(article)

    assert result.is_out_of_scope is True
    assert result.out_of_scope_reason == OUT_OF_SCOPE_ELETTARIA
    assert result.facts == []
    assert result.disambiguation is not None
    assert result.disambiguation.species == "elettaria"
    # Zero extract-price calls should have hit the mock.
    extract_calls = [c for c in client.call_log if c.get("purpose") == "extraction.extract_prices"]
    assert len(extract_calls) == 0


@pytest.mark.asyncio
async def test_disambiguation_rejects_unrelated_article() -> None:
    """An article with no cardamom cues at all → out_of_scope_unrelated."""
    article = _make_article(
        title="A short piece with none of the expected keywords",
        body="This article talks about neither species. It is a filler test.",
        article_id=203,
        matched=[],
    )
    client = MockAnthropicClient()
    agent = ExtractionAgent(llm_client=client)
    result = await agent.extract_from_article(article)
    assert result.is_out_of_scope is True
    assert result.out_of_scope_reason == OUT_OF_SCOPE_UNRELATED
    assert result.facts == []


@pytest.mark.asyncio
async def test_grade_normalization_maps_variants_end_to_end() -> None:
    """Mock returns 'JJ' → final ScrapedPriceFact.grade == 'jumbo_jet'."""
    article = _make_article(
        title="Nepal cardamom JJ grade firm",
        body="Jumbo Jet grade Nepal Amomum cardamom held firm at Rs 2,400/kg in Ilam.",
        article_id=301,
    )
    client = MockAnthropicClient()
    _register_extraction_response(
        client,
        article=article,
        facts=[
            LLMExtractedFact(
                claim_type="price",
                grade_raw="JJ",  # Raw variant the LLM might emit
                value_numeric=2400.0,
                unit="NPR/kg",
                location="Ilam",
                event_date=date(2026, 7, 3),
                is_official_source=False,
            )
        ],
    )
    agent = ExtractionAgent(llm_client=client)
    result = await agent.extract_from_article(article)

    assert len(result.facts) == 1
    assert result.facts[0].grade == "jumbo_jet"


@pytest.mark.asyncio
async def test_never_fabricates_price_when_prose_only() -> None:
    """If the mock returns a purely qualitative fact (no number), no numeric
    fact is emitted.  The pipeline must NOT invent a price."""
    article = _make_article(
        title="Nepal cardamom prices rise sharply",
        body=(
            "Traders at Birtamod said Nepal large cardamom prices rose sharply "
            "this week amid tight supply. No exact figures were quoted."
        ),
        article_id=401,
    )
    client = MockAnthropicClient()
    _register_extraction_response(
        client,
        article=article,
        facts=[
            LLMExtractedFact(
                claim_type="policy_event",
                grade_raw="bold",
                value_numeric=None,  # qualitative only
                unit=None,
                location="Birtamod",
                event_date=date(2026, 7, 3),
                quote="prices rose sharply this week amid tight supply",
                is_official_source=False,
            )
        ],
        notes="qualitative only; no numeric figures in source",
    )
    agent = ExtractionAgent(llm_client=client)
    result = await agent.extract_from_article(article)

    # No numeric fact should escape — the qualitative row is dropped from
    # ScrapedPriceFact because that DTO requires value_numeric > 0.
    assert result.facts == []
    # But the pipeline still ran successfully (not out-of-scope).
    assert result.is_out_of_scope is False


@pytest.mark.asyncio
async def test_confidence_assignment_high_for_official() -> None:
    """is_official_source=True (e.g. Spices Board mention) → high confidence."""
    article = _make_article(
        title="Spices Board reports Sikkim Badadana at Rs 2,100/kg",
        body=(
            "Spices Board of India's daily domestic price bulletin listed "
            "Badadana grade large cardamom at Singtam auction at Rs 2,100/kg."
        ),
        article_id=501,
    )
    client = MockAnthropicClient()
    _register_extraction_response(
        client,
        article=article,
        facts=[
            LLMExtractedFact(
                claim_type="price",
                grade_raw="Badadana",
                value_numeric=2100.0,
                unit="INR/kg",
                location="Singtam",
                event_date=date(2026, 7, 3),
                quote="Badadana grade ... Rs 2,100/kg",
                is_official_source=True,
            )
        ],
    )
    agent = ExtractionAgent(llm_client=client)
    result = await agent.extract_from_article(article)

    assert len(result.facts) == 1
    assert result.facts[0].confidence == "high"
    assert result.facts[0].grade == "badadana"


@pytest.mark.asyncio
async def test_mock_client_call_log_records_every_call() -> None:
    """Every LLM invocation should leave a call_log entry."""
    article = _make_article(
        title="Nepal Amomum piece",
        body="Nepal Bold Amomum cardamom traded at Rs 2,500/kg in Ilam.",
        article_id=601,
    )
    client = MockAnthropicClient()
    _register_extraction_response(
        client,
        article=article,
        facts=[
            LLMExtractedFact(
                claim_type="price",
                grade_raw="Bold",
                value_numeric=2500.0,
                unit="NPR/kg",
                location="Ilam",
                event_date=date(2026, 7, 3),
            )
        ],
    )
    agent = ExtractionAgent(llm_client=client)
    await agent.extract_from_article(article)

    # Rule-based disambiguation short-circuits, so we expect exactly one call
    # (the extraction call).
    assert len(client.call_log) == 1
    assert client.call_log[0]["purpose"] == "extraction.extract_prices"
    assert client.call_log[0]["success"] is True
    assert client.call_log[0]["prompt_hash"] == hash_prompt(
        EXTRACTION_SYSTEM_PROMPT,
        build_extraction_user_prompt(
            article.title, article.body, list(article.matched_keywords)
        ),
    )


# --------------------------------------------------------------------------- #
# Service-level tests (with an in-memory SQLite DB)                            #
# --------------------------------------------------------------------------- #


@pytest.fixture()
def sqlite_engine(tmp_path):
    """Fresh SQLite engine with FKs enabled and the full schema materialised."""
    db_path = tmp_path / "extraction_test.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def db_session(sqlite_engine):
    factory = sessionmaker(
        bind=sqlite_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        future=True,
    )
    sess = factory()
    try:
        yield sess
    finally:
        sess.close()


@pytest.mark.asyncio
async def test_extraction_service_marks_article_processed(
    db_session,
) -> None:
    """process_pending_articles flips ``extracted=True`` on a successful run."""
    from shared.config import Config

    article_row = Article(
        source_url="https://kathmandupost.com/nepal-cardamom-boom",
        title="Nepal Amomum cardamom exports climb",
        summary=(
            "Large cardamom (Amomum) exports from Ilam and Panchthar surged "
            "with Bold grade fetching Rs 2,700/kg in Birtamod auctions."
        ),
        published_date=datetime(2026, 7, 3, tzinfo=UTC),
        matched_keywords=["cardamom"],
        text_hash="a" * 64,
        extracted=False,
    )
    db_session.add(article_row)
    db_session.flush()
    article_id = article_row.id

    claim = ArticleClaim(
        id=article_id,
        title=article_row.title,
        body=article_row.summary or "",
        source_url=article_row.source_url,
        published_date=article_row.published_date.date(),
        fetch_datetime=FETCH_DT,
        matched_keywords=list(article_row.matched_keywords or []),
        source_tier=3,
    )
    client = MockAnthropicClient()
    _register_extraction_response(
        client,
        article=claim,
        facts=[
            LLMExtractedFact(
                claim_type="price",
                grade_raw="Bold",
                value_numeric=2700.0,
                unit="NPR/kg",
                location="Birtamod",
                event_date=date(2026, 7, 3),
                is_official_source=False,
            )
        ],
    )

    summary = await process_pending_articles(
        session=db_session,
        llm_client=client,
        config=Config(),
        limit=5,
    )

    assert summary.articles_scanned == 1
    assert summary.articles_processed == 1
    assert summary.articles_failed == 0
    assert summary.facts_inserted == 1

    # The article row is now marked extracted=True.
    db_session.expire_all()
    refetched = db_session.execute(
        select(Article).where(Article.id == article_id)
    ).scalar_one()
    assert refetched.extracted is True

    # And a PriceFact row landed with the expected shape.
    fact_row = db_session.execute(select(PriceFact)).scalar_one()
    assert fact_row.value_numeric == pytest.approx(2700.0)
    assert fact_row.grade.value == "bold"
    assert fact_row.source_tier == 3


@pytest.mark.asyncio
async def test_extraction_service_skips_out_of_scope_but_still_marks(
    db_session,
) -> None:
    """Elettaria article is out-of-scope; still gets marked extracted=True
    so we don't re-process it every run."""
    from shared.config import Config

    article_row = Article(
        source_url="https://kathmandupost.com/kerala-green-cardamom",
        title="Kerala green cardamom prices at Kumily",
        summary=(
            "Elettaria cardamomum trades at Kumily auction hall in Idukki, "
            "Kerala firmed to Rs 1,700/kg for 8mm grade."
        ),
        published_date=datetime(2026, 7, 3, tzinfo=UTC),
        matched_keywords=["cardamom"],
        text_hash="b" * 64,
        extracted=False,
    )
    db_session.add(article_row)
    db_session.flush()

    summary = await process_pending_articles(
        session=db_session,
        llm_client=MockAnthropicClient(),
        config=Config(),
        limit=5,
    )
    assert summary.articles_out_of_scope == 1
    assert summary.facts_inserted == 0

    db_session.expire_all()
    refetched = db_session.execute(select(Article)).scalar_one()
    assert refetched.extracted is True


# --------------------------------------------------------------------------- #
# Prompt-hash / mock determinism                                               #
# --------------------------------------------------------------------------- #


def test_hash_prompt_stable_across_calls() -> None:
    """Same inputs → same hash."""
    a = hash_prompt("system-A", "user-A")
    b = hash_prompt("system-A", "user-A")
    assert a == b
    assert a != hash_prompt("system-A", "user-B")
    assert len(a) == 64  # SHA-256 hex


def test_mock_returns_schema_default_when_no_canned_response() -> None:
    """Fallback path: no response registered → schema default."""
    import asyncio

    client = MockAnthropicClient()

    async def _call():
        return await client.complete_structured(
            system="unregistered-system",
            user="unregistered-user",
            output_schema=LLMDisambiguation,
        )

    result = asyncio.run(_call())
    assert isinstance(result, LLMDisambiguation)
    # Default species is "unknown" per schema definition.
    assert result.species in {"amomum", "elettaria", "unknown"}


def test_disambiguation_prompt_builds_without_errors() -> None:
    prompt = build_disambiguation_user_prompt("t", "b")
    assert "t" in prompt and "b" in prompt
    assert DISAMBIGUATION_SYSTEM_PROMPT  # non-empty
