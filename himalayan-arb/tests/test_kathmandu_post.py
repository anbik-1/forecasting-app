"""Tests for :mod:`ingestion.kathmandu_post`.

Two disjoint groups:
1. **Parser tests** — feed a fixture RSS XML through :func:`parse_rss_bytes`.
2. **Fetcher tests** — httpx.MockTransport via :func:`_build_transport`.

Never hits the live Kathmandu Post RSS URL.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from ingestion.kathmandu_post import (
    COMMODITY_KEYWORDS,
    RATE_LIMIT_KEY,
    SOURCE_NAME,
    SOURCE_TIER,
    fetch_kathmandu_post,
    parse_rss_bytes,
)
from ingestion.schemas import ArticleClaim
from shared.config import Config
from shared.exceptions import IngestionError

FIXTURE_URL = "https://kathmandupost.com/rss"
FIXTURE_FETCH_DT = datetime(2026, 7, 4, 6, 30, 0, tzinfo=UTC)


@pytest.fixture
def sample_rss(repo_root: Path) -> bytes:
    return (repo_root / "tests" / "fixtures" / "kathmandu_post_sample.xml").read_bytes()


@pytest.fixture
def parsed_claims(sample_rss: bytes) -> list[ArticleClaim]:
    return parse_rss_bytes(sample_rss, fetch_dt=FIXTURE_FETCH_DT)


# ===========================================================================
# Parser
# ===========================================================================


class TestParseKeywordFilter:
    def test_only_commodity_entries_emitted(self, parsed_claims: list[ArticleClaim]) -> None:
        # Fixture has 5 items:
        #  1. Cardamom (alaichi)      -> match
        #  2. Ginger (aduwa) Kalimati -> match
        #  3. Amriso (kucho, broom)   -> match
        #  4. Ring Road floods        -> no match
        #  5. Cricket                 -> no match
        assert len(parsed_claims) == 3

    def test_matched_keywords_populated(self, parsed_claims: list[ArticleClaim]) -> None:
        for claim in parsed_claims:
            assert len(claim.matched_keywords) >= 1
            assert all(k in COMMODITY_KEYWORDS for k in claim.matched_keywords)

    def test_cardamom_entry_matches_alaichi_and_cardamom(
        self, parsed_claims: list[ArticleClaim]
    ) -> None:
        cardamom = next(c for c in parsed_claims if "cardamom" in c.title.lower())
        # Body mentions both 'cardamom' and 'alaichi'.
        assert "cardamom" in cardamom.matched_keywords
        assert "alaichi" in cardamom.matched_keywords

    def test_amriso_entry_matches_multiple_keywords(
        self, parsed_claims: list[ArticleClaim]
    ) -> None:
        amriso = next(c for c in parsed_claims if "amriso" in c.title.lower())
        matched = set(amriso.matched_keywords)
        # Body mentions amriso, broom grass, kucho.
        assert "amriso" in matched
        assert "kucho" in matched
        assert "broom grass" in matched


class TestParseShape:
    def test_all_claims_have_source_url(self, parsed_claims: list[ArticleClaim]) -> None:
        assert all(c.source_url.startswith("https://kathmandupost.com/") for c in parsed_claims)

    def test_all_claims_have_title(self, parsed_claims: list[ArticleClaim]) -> None:
        assert all(len(c.title) > 0 for c in parsed_claims)

    def test_all_claims_have_fetched_at(self, parsed_claims: list[ArticleClaim]) -> None:
        assert all(c.fetched_at == FIXTURE_FETCH_DT for c in parsed_claims)

    def test_all_claims_have_published_date(
        self, parsed_claims: list[ArticleClaim]
    ) -> None:
        # Fixture entries all have pubDate.
        for c in parsed_claims:
            assert c.published_date is not None
            assert c.published_date.tzinfo is not None

    def test_text_hash_is_deterministic_sha256(
        self, parsed_claims: list[ArticleClaim]
    ) -> None:
        for c in parsed_claims:
            assert len(c.raw_text_hash) == 64
            assert all(ch in "0123456789abcdef" for ch in c.raw_text_hash)

    def test_source_name_is_kathmandu_post(
        self, parsed_claims: list[ArticleClaim]
    ) -> None:
        assert all(c.source_name == SOURCE_NAME for c in parsed_claims)


class TestParseIdempotency:
    def test_hash_stable_across_parses(self, sample_rss: bytes) -> None:
        a = parse_rss_bytes(sample_rss, fetch_dt=FIXTURE_FETCH_DT)
        b = parse_rss_bytes(sample_rss, fetch_dt=FIXTURE_FETCH_DT)
        for x, y in zip(a, b):
            assert x.raw_text_hash == y.raw_text_hash
            assert x.source_url == y.source_url


class TestParseRobustness:
    def test_empty_rss_returns_empty_list(self) -> None:
        empty = b"<?xml version='1.0'?><rss version='2.0'><channel></channel></rss>"
        claims = parse_rss_bytes(empty, fetch_dt=FIXTURE_FETCH_DT)
        assert claims == []

    def test_malformed_input_never_raises(self) -> None:
        # feedparser is famously permissive; verify our wrapper doesn't crash.
        garbage = b"<<<not xml at all >>>"
        parse_rss_bytes(garbage, fetch_dt=FIXTURE_FETCH_DT)  # should not raise

    def test_entry_without_link_is_skipped(self) -> None:
        xml = b"""<?xml version='1.0'?>
<rss version='2.0'><channel>
  <title>T</title>
  <item>
    <title>Cardamom rally</title>
    <description>Prices up</description>
  </item>
</channel></rss>
"""
        # No <link>; must be skipped.
        claims = parse_rss_bytes(xml, fetch_dt=FIXTURE_FETCH_DT)
        assert claims == []


# ===========================================================================
# Fetch (httpx.MockTransport — no network)
# ===========================================================================


def _make_config(
    monkeypatch: pytest.MonkeyPatch, *, max_retries: int = 2
) -> Config:
    monkeypatch.setenv("KATHMANDU_POST_RSS_URL", FIXTURE_URL)
    monkeypatch.setenv("HTTP_TIMEOUT_SECONDS", "5")
    monkeypatch.setenv("HTTP_MAX_RETRIES", str(max_retries))
    monkeypatch.setenv("HTTP_USER_AGENT", "himalayan-arb-test/0.1")
    return Config()


@pytest.fixture
def fast_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    from ingestion import kathmandu_post as kp

    monkeypatch.setattr(kp, "_RETRY_BASE_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(kp, "_MIN_REQUEST_INTERVAL_SECONDS", 0.0)


def _install_mock(monkeypatch: pytest.MonkeyPatch, handler) -> list[httpx.Request]:
    from ingestion import kathmandu_post as kp

    seen: list[httpx.Request] = []

    def wrapped(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return handler(req)

    monkeypatch.setattr(kp, "_build_transport", lambda: httpx.MockTransport(wrapped))
    return seen


class TestFetch:
    async def test_success_returns_bytes(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_rss: bytes,
        fast_retries: None,
    ) -> None:
        seen = _install_mock(
            monkeypatch, lambda req: httpx.Response(200, content=sample_rss)
        )
        cfg = _make_config(monkeypatch)
        body = await fetch_kathmandu_post(config=cfg)
        assert body == sample_rss
        assert len(seen) == 1

    async def test_ua_header_sent(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_rss: bytes,
        fast_retries: None,
    ) -> None:
        seen = _install_mock(
            monkeypatch, lambda req: httpx.Response(200, content=sample_rss)
        )
        cfg = _make_config(monkeypatch)
        await fetch_kathmandu_post(config=cfg)
        assert seen[0].headers["User-Agent"] == cfg.http_user_agent

    async def test_retries_on_5xx(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_rss: bytes,
        fast_retries: None,
    ) -> None:
        state = {"n": 0}

        def handler(req: httpx.Request) -> httpx.Response:
            state["n"] += 1
            if state["n"] == 1:
                return httpx.Response(500)
            return httpx.Response(200, content=sample_rss)

        _install_mock(monkeypatch, handler)
        cfg = _make_config(monkeypatch, max_retries=3)
        body = await fetch_kathmandu_post(config=cfg)
        assert body == sample_rss

    async def test_raises_on_4xx(
        self, monkeypatch: pytest.MonkeyPatch, fast_retries: None
    ) -> None:
        _install_mock(monkeypatch, lambda req: httpx.Response(404))
        cfg = _make_config(monkeypatch, max_retries=5)
        with pytest.raises(IngestionError):
            await fetch_kathmandu_post(config=cfg)


class TestModuleConstants:
    def test_rate_limit_key(self):
        assert RATE_LIMIT_KEY == "kathmandu_post"

    def test_source_tier_is_two(self):
        assert SOURCE_TIER == 2

    def test_commodity_keywords_contains_all_expected(self):
        for kw in ("cardamom", "alaichi", "ginger", "aduwa", "amriso", "kucho", "broom grass"):
            assert kw in COMMODITY_KEYWORDS
