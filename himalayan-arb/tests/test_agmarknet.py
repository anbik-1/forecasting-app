"""Tests for :mod:`ingestion.agmarknet`.

Groups:
1. **Parser tests** — feed a JSON fixture through :func:`parse_agmarknet_payload`;
   no network.
2. **Fetcher tests** — use :class:`httpx.MockTransport` via the module seam
   :func:`_build_transport` to exercise retry / backoff / auth behaviour
   without touching data.gov.in.

Neither group ever hits the live endpoint. Follows the same pattern as
``tests/test_spices_board_parser.py``.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from ingestion.agmarknet import (
    COMMODITY_SLUG,
    FORM_SLUG,
    GRADE_SLUG,
    PRICE_UNIT,
    RATE_LIMIT_KEY,
    SOURCE_TIER,
    fetch_agmarknet,
    parse_agmarknet_payload,
)
from ingestion.schemas import ScrapedPriceFact
from shared.config import Config
from shared.exceptions import IngestionError

FIXTURE_URL = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
FIXTURE_FETCH_DT = datetime(2026, 7, 4, 6, 30, 0, tzinfo=UTC)


@pytest.fixture
def sample_payload(repo_root: Path) -> dict:
    return json.loads(
        (repo_root / "tests" / "fixtures" / "agmarknet_sample.json").read_text(
            encoding="utf-8"
        )
    )


@pytest.fixture
def parsed_facts(sample_payload: dict) -> list[ScrapedPriceFact]:
    return parse_agmarknet_payload(
        sample_payload, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
    )


# ===========================================================================
# Parser
# ===========================================================================


class TestParseFilters:
    def test_filters_to_target_states_only(self, parsed_facts):
        # Fixture has 3 border-adjacent ginger rows + 1 Karnataka + 1 turmeric + 1 all-dash.
        # Expected: 3 facts (Bihar / West Bengal / Assam).
        assert len(parsed_facts) == 3

    def test_no_karnataka_row(self, parsed_facts):
        assert all(
            "karnataka" not in (f.extraction_note or "").lower() for f in parsed_facts
        )

    def test_no_turmeric_row(self, parsed_facts):
        assert all(f.commodity == COMMODITY_SLUG for f in parsed_facts)

    def test_dash_priced_row_is_skipped(self, parsed_facts):
        # Kalimpong (West Bengal) had all-dash prices → skipped.
        locations = {f.location for f in parsed_facts}
        assert "kalimpong" not in locations


class TestParseShape:
    def test_commodity_is_ginger(self, parsed_facts):
        assert all(f.commodity == COMMODITY_SLUG == "ginger" for f in parsed_facts)

    def test_grade_is_fresh(self, parsed_facts):
        assert all(f.grade == GRADE_SLUG == "fresh" for f in parsed_facts)

    def test_form_is_fresh(self, parsed_facts):
        assert all(f.form == FORM_SLUG == "fresh" for f in parsed_facts)

    def test_unit_is_inr_per_quintal(self, parsed_facts):
        assert all(f.unit == PRICE_UNIT == "INR/quintal" for f in parsed_facts)

    def test_source_tier_is_one(self, parsed_facts):
        assert all(f.source_tier == SOURCE_TIER == 1 for f in parsed_facts)

    def test_modal_price_preferred(self, parsed_facts):
        # Purnea's fixture row has modal=6000; ensure a matching value made it through.
        purnea = [f for f in parsed_facts if f.location == "purnea"]
        assert len(purnea) == 1
        assert purnea[0].value_numeric == 6000.0

    def test_extraction_note_populated(self, parsed_facts):
        for f in parsed_facts:
            assert f.extraction_note is not None
            assert "agmarknet record" in f.extraction_note


class TestParseModalFallbacks:
    def test_missing_modal_falls_back_to_min_max_mean(self):
        payload = {
            "records": [
                {
                    "state": "Bihar",
                    "market": "PatnaTest",
                    "commodity": "Ginger(Green)",
                    "arrival_date": "03/07/2026",
                    "min_price": "4000",
                    "max_price": "6000",
                    # modal missing
                }
            ]
        }
        facts = parse_agmarknet_payload(
            payload, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
        )
        assert len(facts) == 1
        assert facts[0].value_numeric == 5000.0
        assert "mean(min,max)" in (facts[0].extraction_note or "")

    def test_only_min_available_uses_min(self):
        payload = {
            "records": [
                {
                    "state": "Assam",
                    "market": "TeaTown",
                    "commodity": "Ginger(Green)",
                    "arrival_date": "03/07/2026",
                    "min_price": "5500",
                }
            ]
        }
        facts = parse_agmarknet_payload(
            payload, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
        )
        assert len(facts) == 1
        assert facts[0].value_numeric == 5500.0


class TestParseRobustness:
    def test_missing_records_key_returns_empty(self):
        facts = parse_agmarknet_payload(
            {"not_records": []}, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
        )
        assert facts == []

    def test_non_dict_record_is_skipped(self):
        payload = {"records": ["totally-wrong", None]}
        facts = parse_agmarknet_payload(
            payload, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
        )
        assert facts == []

    def test_unparseable_date_is_skipped(self):
        payload = {
            "records": [
                {
                    "state": "Bihar",
                    "market": "X",
                    "commodity": "Ginger(Green)",
                    "arrival_date": "not-a-date",
                    "modal_price": "6000",
                }
            ]
        }
        facts = parse_agmarknet_payload(
            payload, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
        )
        assert facts == []


# ===========================================================================
# Fetch (httpx.MockTransport — no network)
# ===========================================================================


def _make_config(
    monkeypatch: pytest.MonkeyPatch,
    *,
    api_key: str | None = "test-key-abc123",
    max_retries: int = 2,
) -> Config:
    monkeypatch.setenv("HTTP_TIMEOUT_SECONDS", "5")
    monkeypatch.setenv("HTTP_MAX_RETRIES", str(max_retries))
    monkeypatch.setenv("HTTP_USER_AGENT", "himalayan-arb-test/0.1")
    if api_key is not None:
        monkeypatch.setenv("AGMARKNET_API_KEY", api_key)
    else:
        monkeypatch.delenv("AGMARKNET_API_KEY", raising=False)
    return Config()


@pytest.fixture
def fast_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    from ingestion import agmarknet as ag

    monkeypatch.setattr(ag, "_RETRY_BASE_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(ag, "_MIN_REQUEST_INTERVAL_SECONDS", 0.0)


def _install_mock(monkeypatch: pytest.MonkeyPatch, handler) -> list[httpx.Request]:
    from ingestion import agmarknet as ag

    seen: list[httpx.Request] = []

    def wrapped(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return handler(req)

    monkeypatch.setattr(ag, "_build_transport", lambda: httpx.MockTransport(wrapped))
    return seen


class TestFetchAuth:
    async def test_missing_key_raises_clear_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cfg = _make_config(monkeypatch, api_key=None)
        with pytest.raises(IngestionError) as exc_info:
            await fetch_agmarknet(config=cfg)
        assert "AGMARKNET_API_KEY not set" in str(exc_info.value)
        assert "SETUP.md" in str(exc_info.value)

    async def test_key_is_sent_as_api_key_param(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_payload: dict,
        fast_retries: None,
    ) -> None:
        seen = _install_mock(
            monkeypatch,
            lambda req: httpx.Response(200, json=sample_payload),
        )
        cfg = _make_config(monkeypatch, api_key="secret-42")
        await fetch_agmarknet(config=cfg)
        assert len(seen) == 1
        assert "api-key=secret-42" in str(seen[0].url)
        assert "format=json" in str(seen[0].url)


class TestFetchBehaviour:
    async def test_success_returns_payload(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_payload: dict,
        fast_retries: None,
    ) -> None:
        _install_mock(monkeypatch, lambda req: httpx.Response(200, json=sample_payload))
        cfg = _make_config(monkeypatch)
        body = await fetch_agmarknet(config=cfg)
        assert body["records"][0]["commodity"] == "Ginger(Green)"

    async def test_retries_on_5xx(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_payload: dict,
        fast_retries: None,
    ) -> None:
        state = {"n": 0}

        def handler(req: httpx.Request) -> httpx.Response:
            state["n"] += 1
            if state["n"] == 1:
                return httpx.Response(502)
            return httpx.Response(200, json=sample_payload)

        _install_mock(monkeypatch, handler)
        cfg = _make_config(monkeypatch, max_retries=3)
        body = await fetch_agmarknet(config=cfg)
        assert body["records"][0]["commodity"] == "Ginger(Green)"
        assert state["n"] == 2

    async def test_raises_on_4xx_immediately(
        self, monkeypatch: pytest.MonkeyPatch, fast_retries: None
    ) -> None:
        calls = {"n": 0}

        def handler(req: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            return httpx.Response(401, text="unauthorized")

        _install_mock(monkeypatch, handler)
        cfg = _make_config(monkeypatch, max_retries=5)
        with pytest.raises(IngestionError) as exc_info:
            await fetch_agmarknet(config=cfg)
        assert "client error" in str(exc_info.value).lower()
        assert calls["n"] == 1  # no retry on 4xx

    async def test_raises_after_all_retries(
        self, monkeypatch: pytest.MonkeyPatch, fast_retries: None
    ) -> None:
        _install_mock(monkeypatch, lambda req: httpx.Response(503))
        cfg = _make_config(monkeypatch, max_retries=2)
        with pytest.raises(IngestionError) as exc_info:
            await fetch_agmarknet(config=cfg)
        assert exc_info.value.context["attempts"] == 3


class TestModuleConstants:
    def test_rate_limit_key(self):
        assert RATE_LIMIT_KEY == "agmarknet"

    def test_source_tier_is_one(self):
        assert SOURCE_TIER == 1
