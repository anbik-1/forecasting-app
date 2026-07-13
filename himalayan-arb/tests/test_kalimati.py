"""Tests for :mod:`ingestion.kalimati`.

Two disjoint groups:
1. **Parser tests** — feed a fixture JSON list through :func:`parse_kalimati_payload`.
2. **Fetcher tests** — verify soft-fail (no raise) on 404, network error, and
   malformed JSON, plus the happy-path shape via httpx.MockTransport.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from ingestion.kalimati import (
    COMMODITY_SLUG,
    FORM_SLUG,
    MARKET_SLUG,
    PRICE_UNIT,
    RATE_LIMIT_KEY,
    SOURCE_TIER,
    fetch_kalimati,
    parse_kalimati_payload,
)
from ingestion.schemas import ScrapedPriceFact
from shared.config import Config

FIXTURE_URL = "https://kalimati.rate.pipeit.com.np/api/v1/wholesale"
FIXTURE_FETCH_DT = datetime(2026, 7, 4, 6, 30, 0, tzinfo=UTC)


@pytest.fixture
def sample_records(repo_root: Path) -> list[dict]:
    return json.loads(
        (repo_root / "tests" / "fixtures" / "kalimati_sample.json").read_text(
            encoding="utf-8"
        )
    )


@pytest.fixture
def parsed_facts(sample_records: list[dict]) -> list[ScrapedPriceFact]:
    return parse_kalimati_payload(
        sample_records, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
    )


# ===========================================================================
# Parser
# ===========================================================================


class TestParseFilters:
    def test_only_ginger_rows_emitted(self, parsed_facts: list[ScrapedPriceFact]) -> None:
        # Fixture has 5 items: Ginger, Ginger Dry, Tomato, Onion, Aduwa (Local).
        # Match: 3 (Ginger, Ginger Dry, Aduwa).
        assert len(parsed_facts) == 3

    def test_excludes_tomato_and_onion(self, parsed_facts: list[ScrapedPriceFact]) -> None:
        for f in parsed_facts:
            assert f.commodity == COMMODITY_SLUG


class TestParseShape:
    def test_commodity_is_ginger(self, parsed_facts: list[ScrapedPriceFact]) -> None:
        assert all(f.commodity == COMMODITY_SLUG == "ginger" for f in parsed_facts)

    def test_form_is_fresh(self, parsed_facts: list[ScrapedPriceFact]) -> None:
        assert all(f.form == FORM_SLUG == "fresh" for f in parsed_facts)

    def test_market_is_kathmandu(self, parsed_facts: list[ScrapedPriceFact]) -> None:
        assert all(f.location == MARKET_SLUG == "kathmandu" for f in parsed_facts)

    def test_unit_normalised_to_npr_per_kg(self, parsed_facts: list[ScrapedPriceFact]) -> None:
        # Fixture reports 'Rs/Kg'; parser should normalise.
        assert all(f.unit == PRICE_UNIT == "NPR/kg" for f in parsed_facts)

    def test_source_tier_is_two(self, parsed_facts: list[ScrapedPriceFact]) -> None:
        assert all(f.source_tier == SOURCE_TIER == 2 for f in parsed_facts)

    def test_avg_price_used(self, parsed_facts: list[ScrapedPriceFact]) -> None:
        # Fixture ginger avg=120.
        ginger = [f for f in parsed_facts if 100 <= f.value_numeric <= 130]
        assert len(ginger) >= 1

    def test_extraction_note_populated(self, parsed_facts: list[ScrapedPriceFact]) -> None:
        for f in parsed_facts:
            assert f.extraction_note is not None
            assert "kalimati record" in f.extraction_note


class TestParseRobustness:
    def test_empty_list_returns_empty(self) -> None:
        assert parse_kalimati_payload([], source_url=FIXTURE_URL) == []

    def test_non_dict_records_skipped(self) -> None:
        facts = parse_kalimati_payload(
            [None, "wrong", 42, {"name": "Ginger", "avg": 100, "unit": "Rs/Kg"}],
            source_url=FIXTURE_URL,
            fetch_dt=FIXTURE_FETCH_DT,
        )
        assert len(facts) == 1

    def test_missing_prices_are_skipped(self) -> None:
        payload = [{"name": "Ginger", "unit": "Rs/Kg", "date": "2026-07-03"}]
        facts = parse_kalimati_payload(
            payload, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
        )
        assert facts == []


# ===========================================================================
# Fetch (never raises — best-effort discipline)
# ===========================================================================


def _make_config(
    monkeypatch: pytest.MonkeyPatch, *, max_retries: int = 1
) -> Config:
    monkeypatch.setenv("KALIMATI_API_URL", FIXTURE_URL)
    monkeypatch.setenv("HTTP_TIMEOUT_SECONDS", "5")
    monkeypatch.setenv("HTTP_MAX_RETRIES", str(max_retries))
    monkeypatch.setenv("HTTP_USER_AGENT", "himalayan-arb-test/0.1")
    return Config()


@pytest.fixture
def fast_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    from ingestion import kalimati as k

    monkeypatch.setattr(k, "_RETRY_BASE_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(k, "_MIN_REQUEST_INTERVAL_SECONDS", 0.0)


def _install_mock(monkeypatch: pytest.MonkeyPatch, handler) -> list[httpx.Request]:
    from ingestion import kalimati as k

    seen: list[httpx.Request] = []

    def wrapped(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return handler(req)

    monkeypatch.setattr(k, "_build_transport", lambda: httpx.MockTransport(wrapped))
    return seen


class TestFetchNeverRaises:
    async def test_success_returns_records(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_records: list[dict],
        fast_retries: None,
    ) -> None:
        _install_mock(
            monkeypatch, lambda req: httpx.Response(200, json=sample_records)
        )
        cfg = _make_config(monkeypatch)
        records = await fetch_kalimati(config=cfg)
        assert isinstance(records, list)
        assert len(records) == len(sample_records)

    async def test_success_with_data_wrapper(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_records: list[dict],
        fast_retries: None,
    ) -> None:
        _install_mock(
            monkeypatch,
            lambda req: httpx.Response(200, json={"data": sample_records}),
        )
        cfg = _make_config(monkeypatch)
        records = await fetch_kalimati(config=cfg)
        assert len(records) == len(sample_records)

    async def test_404_returns_empty_list(
        self, monkeypatch: pytest.MonkeyPatch, fast_retries: None
    ) -> None:
        _install_mock(monkeypatch, lambda req: httpx.Response(404, text="not found"))
        cfg = _make_config(monkeypatch)
        # MUST NOT raise.
        records = await fetch_kalimati(config=cfg)
        assert records == []

    async def test_network_error_returns_empty_list(
        self, monkeypatch: pytest.MonkeyPatch, fast_retries: None
    ) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("simulated DNS failure", request=req)

        _install_mock(monkeypatch, handler)
        cfg = _make_config(monkeypatch, max_retries=1)
        records = await fetch_kalimati(config=cfg)
        assert records == []

    async def test_malformed_json_returns_empty_list(
        self, monkeypatch: pytest.MonkeyPatch, fast_retries: None
    ) -> None:
        _install_mock(
            monkeypatch, lambda req: httpx.Response(200, text="not json at all {")
        )
        cfg = _make_config(monkeypatch)
        records = await fetch_kalimati(config=cfg)
        assert records == []

    async def test_500_soft_fails_after_retries(
        self, monkeypatch: pytest.MonkeyPatch, fast_retries: None
    ) -> None:
        _install_mock(monkeypatch, lambda req: httpx.Response(500))
        cfg = _make_config(monkeypatch, max_retries=1)
        records = await fetch_kalimati(config=cfg)
        assert records == []


class TestModuleConstants:
    def test_rate_limit_key(self):
        assert RATE_LIMIT_KEY == "kalimati"

    def test_source_tier_is_two(self):
        assert SOURCE_TIER == 2

    def test_market_is_kathmandu(self):
        assert MARKET_SLUG == "kathmandu"


# ===========================================================================
# Official kalimatimarket.gov.np HTML parser
# ===========================================================================

OFFICIAL_URL = "https://kalimatimarket.gov.np/price"


class TestParseKalimatiOfficialHtml:
    @pytest.fixture
    def official_html(self, repo_root) -> str:
        path = repo_root / "tests" / "fixtures" / "kalimati_official_sample.html"
        return path.read_text(encoding="utf-8")

    def test_extracts_ginger_with_devanagari_prices(self, official_html: str) -> None:
        from ingestion.kalimati import OFFICIAL_SOURCE_TIER, parse_kalimati_html

        facts = parse_kalimati_html(
            official_html, source_url=OFFICIAL_URL, fetch_dt=FIXTURE_FETCH_DT
        )
        assert len(facts) == 1
        fact = facts[0]
        assert fact.commodity == "ginger"
        assert fact.grade == "fresh"
        assert fact.location == "kathmandu"
        # Fixture row: अदुवा | के.जी. | रू १५०.०० | रू २००.०० | रू १७५.००
        assert fact.value_numeric == 175.00
        assert fact.unit == "NPR/kg"
        assert fact.source_tier == OFFICIAL_SOURCE_TIER
        assert fact.confidence == "high"

    def test_missing_table_returns_empty(self) -> None:
        from ingestion.kalimati import parse_kalimati_html

        facts = parse_kalimati_html(
            "<html><body><p>no table</p></body></html>",
            source_url=OFFICIAL_URL,
            fetch_dt=FIXTURE_FETCH_DT,
        )
        assert facts == []

    def test_devanagari_price_with_comma(self) -> None:
        from ingestion.kalimati import _parse_devanagari_price

        assert _parse_devanagari_price("रू १,०००.००") == 1000.00
        assert _parse_devanagari_price("रू १७५.००") == 175.00
        assert _parse_devanagari_price("175.50") == 175.50
        assert _parse_devanagari_price("--") is None
        assert _parse_devanagari_price("") is None
