"""Tests for :mod:`ingestion.spices_board`.

Two disjoint test groups:

1. **Parser tests** — feed hand-crafted HTML fixtures through the pure sync
   :func:`ingestion.spices_board.parse_spices_board_html`; no network.
2. **Fetcher tests** — use :class:`httpx.MockTransport` via the module seam
   ``_build_transport`` to exercise retry / backoff / UA behaviour without
   ever touching indianspices.com.

Neither group ever hits the live Spices Board URL. P5 owns the integration
test that goes live.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from ingestion.schemas import ScrapedPriceFact
from ingestion.spices_board import (
    COMMODITY_SLUG,
    PRICE_UNIT,
    RATE_LIMIT_KEY,
    SOURCE_TIER,
    fetch_spices_board,
    parse_spices_board_html,
)
from shared.config import Config
from shared.exceptions import IngestionError

# ---------------------------------------------------------------------------
# Common fixtures
# ---------------------------------------------------------------------------

FIXTURE_URL = "https://www.indianspices.com/marketing/price/domestic/daily-price.html"
FIXTURE_FETCH_DT = datetime(2026, 7, 4, 6, 30, 0, tzinfo=UTC)


@pytest.fixture
def sample_html(repo_root: Path) -> str:
    """Load the hand-crafted Spices Board fixture."""
    path = repo_root / "tests" / "fixtures" / "spices_board_sample.html"
    return path.read_text(encoding="utf-8")


@pytest.fixture
def parsed_facts(sample_html: str) -> list[ScrapedPriceFact]:
    """Convenience: parsed output of the standard fixture."""
    return parse_spices_board_html(
        sample_html, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
    )


ARCHIVE_FIXTURE_URL = (
    "https://www.indianspices.com/marketing/price/domestic/daily-price-large.html"
)


@pytest.fixture
def archive_html(repo_root: Path) -> str:
    """Load the real-site auction-archive fixture (captured 2026-07-13)."""
    path = repo_root / "tests" / "fixtures" / "spices_board_auction_archive.html"
    return path.read_text(encoding="utf-8")


@pytest.fixture
def archive_facts(archive_html: str) -> list[ScrapedPriceFact]:
    return parse_spices_board_html(
        archive_html, source_url=ARCHIVE_FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
    )


# ===========================================================================
# Parser tests — post-2026 auction-archive (long) format
# ===========================================================================


class TestParseAuctionArchive:
    def test_extracts_all_data_rows(
        self, archive_facts: list[ScrapedPriceFact]
    ) -> None:
        """Page 1 of the archive shows 10 result rows."""
        assert len(archive_facts) == 10

    def test_per_row_event_dates(self, archive_facts: list[ScrapedPriceFact]) -> None:
        """Archive rows carry their own auction date, not a single page date."""
        dates = {f.event_date.isoformat() for f in archive_facts}
        assert "2026-07-09" in dates
        assert "2026-07-02" in dates
        assert len(dates) >= 2

    def test_grades_and_markets_classified(
        self, archive_facts: list[ScrapedPriceFact]
    ) -> None:
        assert {f.grade for f in archive_facts} == {"badadana", "chotadana"}
        assert {f.location for f in archive_facts} <= {
            "siliguri",
            "gangtok",
            "singtam",
        }

    def test_known_price_values(self, archive_facts: list[ScrapedPriceFact]) -> None:
        """Spot-check against values visible in the captured fixture."""
        siliguri_bada = [
            f
            for f in archive_facts
            if f.location == "siliguri"
            and f.grade == "badadana"
            and f.event_date.isoformat() == "2026-07-09"
        ]
        assert len(siliguri_bada) == 1
        assert siliguri_bada[0].value_numeric == 1867.00
        assert siliguri_bada[0].unit == PRICE_UNIT
        assert siliguri_bada[0].source_tier == SOURCE_TIER
        assert siliguri_bada[0].commodity == COMMODITY_SLUG

    def test_minimal_archive_table_without_marker_row(self) -> None:
        """Detection falls back to the header-token + heading heuristic."""
        html = """
        <html><body>
        <h2>Auction Price Archive - Spice Name: Large Cardamom</h2>
        <table>
          <tr><td><strong>Sno</strong></td><td><strong>Date of Auction</strong></td>
              <td><strong>Market</strong></td><td><strong>Type</strong></td>
              <td><strong>Price (Rs./Kg)</strong></td></tr>
          <tr><td>1</td><td>11-Jul-2026</td><td>Siliguri</td>
              <td>Badadana</td><td>1900.00</td></tr>
        </table>
        </body></html>
        """
        facts = parse_spices_board_html(
            html, source_url=ARCHIVE_FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
        )
        assert len(facts) == 1
        assert facts[0].event_date.isoformat() == "2026-07-11"
        assert facts[0].value_numeric == 1900.0

    def test_malformed_rows_skipped_not_fatal(self) -> None:
        """Bad dates / prices skip the row; parse still succeeds."""
        html = """
        <html><body>
        <table>
          <tr><td colspan="5">Daily Auction Price of Large Cardamom</td></tr>
          <tr><td>1</td><td>notadate</td><td>Siliguri</td><td>Badadana</td><td>1900</td></tr>
          <tr><td>2</td><td>11-Jul-2026</td><td>Siliguri</td><td>Badadana</td><td>--</td></tr>
          <tr><td>3</td><td>11-Jul-2026</td><td>Gangtok</td><td>Chotadana</td><td>1400.50</td></tr>
        </table>
        </body></html>
        """
        facts = parse_spices_board_html(
            html, source_url=ARCHIVE_FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
        )
        assert len(facts) == 1
        assert facts[0].grade == "chotadana"
        assert facts[0].value_numeric == 1400.50


# ===========================================================================
# Parser tests — legacy wide format
# ===========================================================================


class TestParseExtractsValidRows:
    def test_parse_extracts_all_valid_rows(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        """Fixture: 4 markets × 2 grades = 8 cells, minus 1 dash = 7 facts."""
        assert len(parsed_facts) == 7

    def test_parse_covers_all_expected_markets(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        markets = {f.location for f in parsed_facts}
        assert markets == {"siliguri", "gangtok", "singtam", "melli"}

    def test_parse_covers_both_grades(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        grades = {f.grade for f in parsed_facts}
        assert grades == {"badadana", "chotadana"}

    def test_parse_prices_are_in_realistic_range(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        for fact in parsed_facts:
            assert 1500 <= fact.value_numeric <= 3000, fact

    def test_parse_commodity_slug(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        assert all(f.commodity == COMMODITY_SLUG for f in parsed_facts)

    def test_parse_source_tier_is_one(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        assert all(f.source_tier == SOURCE_TIER == 1 for f in parsed_facts)

    def test_parse_form_is_none_for_cardamom(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        assert all(f.form is None for f in parsed_facts)


# ---------------------------------------------------------------------------
# Grade / market mapping
# ---------------------------------------------------------------------------


class TestGradeMapping:
    def test_parse_grade_mapping_bada_dana(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        siliguri_bada = [
            f for f in parsed_facts if f.location == "siliguri" and f.grade == "badadana"
        ]
        assert len(siliguri_bada) == 1
        assert siliguri_bada[0].value_numeric == 2500

    def test_parse_grade_mapping_chota_dana(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        siliguri_chota = [
            f for f in parsed_facts if f.location == "siliguri" and f.grade == "chotadana"
        ]
        assert len(siliguri_chota) == 1
        assert siliguri_chota[0].value_numeric == 2100

    def test_parse_grade_mapping_unknown_falls_back_to_unspecified(self) -> None:
        html = _minimal_table_html(
            headers=["Auction Centre", "Bada Dana", "Foo Grade"],
            rows=[["Siliguri", "2500", "1800"]],
        )
        facts = parse_spices_board_html(html, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT)
        # Table lacks 'Chota Dana' header → detection falls back to caption/id/keyword
        # match; since our minimal HTML has no such hint, use the caption keyword instead.
        assert any(f.grade == "unspecified" for f in facts), facts
        unspec = next(f for f in facts if f.grade == "unspecified")
        assert unspec.extraction_note is not None
        assert "Foo Grade" in unspec.extraction_note

    def test_parse_grade_variants_map_correctly(self) -> None:
        """'Badadana' (no space) and 'Chotadana' (no space) also map."""
        html = _minimal_table_html(
            headers=["Auction Centre", "Badadana", "Chotadana"],
            rows=[["Gangtok", "2450", "2050"]],
        )
        facts = parse_spices_board_html(html, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT)
        grades = {f.grade for f in facts}
        assert grades == {"badadana", "chotadana"}


class TestMarketNormalization:
    def test_parse_market_normalized_lowercase(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        # No fact should carry an uppercase or mixed-case location.
        for f in parsed_facts:
            assert f.location == f.location.lower(), f

    def test_parse_unknown_market_slug_is_lowercased_raw(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        # 'Melli' is not in the canonical set → lowercased raw, still emitted.
        melli = [f for f in parsed_facts if f.location == "melli"]
        assert len(melli) == 2  # badadana + chotadana
        # And its extraction note should flag the non-canonical mapping.
        assert all(
            "non-canonical" in (f.extraction_note or "") for f in melli
        ), melli


# ---------------------------------------------------------------------------
# Skip / no-fabrication behaviour
# ---------------------------------------------------------------------------


class TestSkipsAndNeverFabricates:
    def test_parse_skips_empty_cells_with_warning(
        self,
        sample_html: str,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="ingestion.spices_board"):
            facts = parse_spices_board_html(
                sample_html, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
            )

        # Exactly one cell in the fixture is a dash (Singtam / Chota Dana).
        assert len(facts) == 7
        skip_records = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(skip_records) >= 1
        joined = " ".join(r.getMessage() for r in skip_records)
        assert "skip_cell" in joined

    def test_parse_never_fabricates_when_cell_is_dash(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        # Singtam has only Bada Dana; the Chota Dana cell is a dash in the fixture.
        singtam = [f for f in parsed_facts if f.location == "singtam"]
        assert len(singtam) == 1
        assert singtam[0].grade == "badadana"

    def test_parse_never_fabricates_various_empty_markers(self) -> None:
        for marker in ("-", "--", "N/A", "NA", "", "nil"):
            html = _minimal_table_html(
                headers=["Auction Centre", "Bada Dana", "Chota Dana"],
                rows=[["Siliguri", "2500", marker]],
            )
            facts = parse_spices_board_html(
                html, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
            )
            # One fact only (Bada Dana), the Chota Dana cell must be skipped.
            assert len(facts) == 1, (marker, facts)
            assert facts[0].grade == "badadana"


# ---------------------------------------------------------------------------
# Structural failure
# ---------------------------------------------------------------------------


class TestStructuralFailure:
    def test_parse_raises_on_missing_table(self) -> None:
        html = "<html><body><p>No tables here at all.</p></body></html>"
        with pytest.raises(IngestionError) as exc_info:
            parse_spices_board_html(
                html, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
            )
        assert "table not found" in str(exc_info.value).lower()
        assert exc_info.value.context.get("source_url") == FIXTURE_URL

    def test_parse_raises_when_only_unrelated_tables_present(self) -> None:
        html = """
        <html><body>
        <table><tr><th>Turmeric</th><th>Price</th></tr>
               <tr><td>Erode</td><td>150</td></tr></table>
        </body></html>
        """
        with pytest.raises(IngestionError):
            parse_spices_board_html(
                html, source_url=FIXTURE_URL, fetch_dt=FIXTURE_FETCH_DT
            )


# ---------------------------------------------------------------------------
# Metadata population
# ---------------------------------------------------------------------------


class TestMetadataPopulated:
    def test_parse_source_url_and_fetch_datetime_populated(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        for f in parsed_facts:
            assert f.source_url == FIXTURE_URL
            assert f.fetch_datetime == FIXTURE_FETCH_DT
            # tz-aware
            assert f.fetch_datetime.tzinfo is not None

    def test_parse_price_unit_is_inr_per_kg(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        assert all(f.unit == PRICE_UNIT == "INR/kg" for f in parsed_facts)

    def test_parse_event_date_from_page_or_fallback(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        # Fixture advertises 03-Jul-2026 in the header text.
        for f in parsed_facts:
            assert f.event_date.year == 2026
            assert f.event_date.month == 7

    def test_parse_extraction_note_present(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        for f in parsed_facts:
            assert f.extraction_note is not None
            assert "row" in f.extraction_note.lower()

    def test_parse_confidence_is_high_for_tier_one(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        assert all(f.confidence == "high" for f in parsed_facts)


# ---------------------------------------------------------------------------
# DTO immutability
# ---------------------------------------------------------------------------


class TestScrapedFactFrozen:
    def test_scraped_fact_frozen(
        self, parsed_facts: list[ScrapedPriceFact]
    ) -> None:
        fact = parsed_facts[0]
        with pytest.raises(ValidationError):
            fact.value_numeric = 9999.0  # type: ignore[misc]

    def test_scraped_fact_rejects_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            ScrapedPriceFact(
                commodity="large_cardamom",
                grade="badadana",
                value_numeric=2500,
                unit="INR/kg",
                location="siliguri",
                event_date=FIXTURE_FETCH_DT.date(),
                fetch_datetime=FIXTURE_FETCH_DT,
                source_url=FIXTURE_URL,
                source_tier=1,
                bogus_field="nope",  # type: ignore[call-arg]
            )

    def test_scraped_fact_rejects_zero_or_negative_price(self) -> None:
        for bad_price in (0, -1, -0.5):
            with pytest.raises(ValidationError):
                ScrapedPriceFact(
                    commodity="large_cardamom",
                    grade="badadana",
                    value_numeric=bad_price,
                    unit="INR/kg",
                    location="siliguri",
                    event_date=FIXTURE_FETCH_DT.date(),
                    fetch_datetime=FIXTURE_FETCH_DT,
                    source_url=FIXTURE_URL,
                    source_tier=1,
                )


# ---------------------------------------------------------------------------
# Module constants
# ---------------------------------------------------------------------------


class TestModuleConstants:
    def test_rate_limit_key_is_spices_board(self) -> None:
        assert RATE_LIMIT_KEY == "spices_board"

    def test_source_tier_is_one(self) -> None:
        assert SOURCE_TIER == 1


# ===========================================================================
# Fetch tests  (httpx.MockTransport — no network)
# ===========================================================================


def _make_fetch_config(monkeypatch: pytest.MonkeyPatch, **overrides: object) -> Config:
    """Build a Config for fetch tests with fast retries (no 2s sleeps)."""
    monkeypatch.setenv(
        "SPICES_BOARD_DAILY_URL",
        str(overrides.get("spices_board_daily_url", FIXTURE_URL)),
    )
    monkeypatch.setenv(
        "HTTP_USER_AGENT", str(overrides.get("http_user_agent", "himalayan-arb-test/0.1"))
    )
    monkeypatch.setenv("HTTP_TIMEOUT_SECONDS", str(overrides.get("http_timeout_seconds", 5)))
    monkeypatch.setenv("HTTP_MAX_RETRIES", str(overrides.get("http_max_retries", 2)))
    return Config()


@pytest.fixture
def fast_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Zero out retry delays so mocked-fetch tests run in milliseconds."""
    from ingestion import spices_board as sb

    monkeypatch.setattr(sb, "_RETRY_BASE_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(sb, "_MIN_REQUEST_INTERVAL_SECONDS", 0.0)


def _install_mock_transport(
    monkeypatch: pytest.MonkeyPatch, handler
) -> list[httpx.Request]:
    """Replace ``_build_transport`` with a MockTransport wrapping ``handler``.

    Returns a list that gets appended-to on every request the handler sees,
    so tests can assert on the exact requests.
    """
    from ingestion import spices_board as sb

    seen: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    monkeypatch.setattr(sb, "_build_transport", lambda: httpx.MockTransport(wrapped))
    return seen


class TestFetch:
    async def test_fetch_success(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_html: str,
        fast_retries: None,
    ) -> None:
        seen = _install_mock_transport(
            monkeypatch,
            lambda req: httpx.Response(200, text=sample_html),
        )
        cfg = _make_fetch_config(monkeypatch)
        body = await fetch_spices_board(config=cfg)
        assert body == sample_html
        assert len(seen) == 1
        assert str(seen[0].url) == FIXTURE_URL

    async def test_fetch_retries_on_5xx(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_html: str,
        fast_retries: None,
    ) -> None:
        call_count = {"n": 0}

        def handler(req: httpx.Request) -> httpx.Response:
            call_count["n"] += 1
            if call_count["n"] == 1:
                return httpx.Response(503, text="Service Unavailable")
            return httpx.Response(200, text=sample_html)

        _install_mock_transport(monkeypatch, handler)
        cfg = _make_fetch_config(monkeypatch, http_max_retries=3)
        body = await fetch_spices_board(config=cfg)
        assert body == sample_html
        assert call_count["n"] == 2  # 1 failure + 1 success

    async def test_fetch_raises_on_exhausted_retries(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fast_retries: None,
    ) -> None:
        _install_mock_transport(
            monkeypatch,
            lambda req: httpx.Response(503, text="Service Unavailable"),
        )
        cfg = _make_fetch_config(monkeypatch, http_max_retries=2)
        with pytest.raises(IngestionError) as exc_info:
            await fetch_spices_board(config=cfg)
        assert "after all retries" in str(exc_info.value).lower()
        assert exc_info.value.context["last_status"] == 503
        assert exc_info.value.context["attempts"] == 3  # max_retries + 1

    async def test_fetch_raises_immediately_on_4xx(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fast_retries: None,
    ) -> None:
        call_count = {"n": 0}

        def handler(req: httpx.Request) -> httpx.Response:
            call_count["n"] += 1
            return httpx.Response(404, text="Not Found")

        _install_mock_transport(monkeypatch, handler)
        cfg = _make_fetch_config(monkeypatch, http_max_retries=5)
        with pytest.raises(IngestionError) as exc_info:
            await fetch_spices_board(config=cfg)
        assert "client error" in str(exc_info.value).lower()
        assert call_count["n"] == 1  # no retry on 4xx

    async def test_fetch_respects_user_agent_header(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_html: str,
        fast_retries: None,
    ) -> None:
        seen = _install_mock_transport(
            monkeypatch,
            lambda req: httpx.Response(200, text=sample_html),
        )
        cfg = _make_fetch_config(
            monkeypatch, http_user_agent="himalayan-arb/0.1 (+contact:test@example.com)"
        )
        await fetch_spices_board(config=cfg)
        assert seen[0].headers["User-Agent"] == cfg.http_user_agent
        # Sanity: we are NOT spoofing a browser UA.
        assert "Mozilla" not in seen[0].headers["User-Agent"]

    async def test_fetch_retries_on_network_error(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sample_html: str,
        fast_retries: None,
    ) -> None:
        call_count = {"n": 0}

        def handler(req: httpx.Request) -> httpx.Response:
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise httpx.ConnectError("simulated DNS failure", request=req)
            return httpx.Response(200, text=sample_html)

        _install_mock_transport(monkeypatch, handler)
        cfg = _make_fetch_config(monkeypatch, http_max_retries=3)
        body = await fetch_spices_board(config=cfg)
        assert body == sample_html
        assert call_count["n"] == 2


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _minimal_table_html(headers: list[str], rows: list[list[str]]) -> str:
    """Build a minimal 'Large Cardamom' HTML doc with the given table shape.

    Ensures the parser's table-locator matches by including 'large cardamom'
    in the caption.
    """
    th = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows
    )
    return f"""
    <html><body>
    <table>
      <caption>Large Cardamom - test</caption>
      <thead><tr>{th}</tr></thead>
      <tbody>{body}</tbody>
    </table>
    </body></html>
    """
