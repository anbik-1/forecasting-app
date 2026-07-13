"""Kalimati wholesale rate — Kathmandu ginger price ingestion.

Kalimati is Kathmandu's largest wholesale market for produce.  A community
wrapper (``adityathebe/kalimati-rate``) exposes the daily rate list as JSON.
We consume that wrapper for ginger observations (``commodity='ginger'``,
``form='fresh'``, ``market='kathmandu'``) — Kalimati does NOT trade
cardamom or amriso, so we filter to ginger only.

Best-effort discipline
----------------------
This is a **nice-to-have** source: the wrapper is community-maintained and
occasionally 404s during outages.  Per the spec, this module does NOT raise
on unreachability — it logs a WARNING and returns an empty list so the
scheduler treats it as a soft failure.  All *other* errors (JSON decode
failures, malformed records) still surface as warnings but never propagate.

Testability
-----------
Same pattern as the other sources: ``_build_transport`` is the seam;
``parse_kalimati_payload`` is a pure sync function against a fixture.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

import httpx

from ingestion.schemas import ScrapedPriceFact
from shared.logging import get_logger

if TYPE_CHECKING:
    from shared.config import Config

# ---------------------------------------------------------------------------
# Module-level constants
# ---------------------------------------------------------------------------

RATE_LIMIT_KEY: str = "kalimati"
SOURCE_TIER: int = 2  # community wrapper, not the primary Kalimati site
OFFICIAL_SOURCE_TIER: int = 1  # kalimatimarket.gov.np is the official market site
COMMODITY_SLUG: str = "ginger"
FORM_SLUG: str = "fresh"
MARKET_SLUG: str = "kathmandu"  # Kalimati IS the Kathmandu wholesale market
PRICE_UNIT: str = "NPR/kg"

_GINGER_NAME_TOKENS: tuple[str, ...] = ("ginger", "aduwa", "aduva", "अदुवा")

# Devanagari → ASCII digit translation for the official Nepali-language page.
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

_RETRY_BASE_DELAY_SECONDS: float = 1.0
_MIN_REQUEST_INTERVAL_SECONDS: float = 2.0

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%dT%H:%M:%SZ",
)

_log = get_logger(__name__)
_stdlog = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Transport / config seams
# ---------------------------------------------------------------------------


def _build_transport() -> httpx.AsyncBaseTransport:
    """Factory for the underlying httpx transport. Overridden in tests."""
    return httpx.AsyncHTTPTransport(retries=0)


def _resolve_config(config: Config | None) -> Config:
    if config is not None:
        return config
    from shared.config import Config as _Config  # noqa: N813

    return _Config()


# ---------------------------------------------------------------------------
# fetch_kalimati — async HTTP; NEVER RAISES on unreachability
# ---------------------------------------------------------------------------


async def fetch_kalimati(
    config: Config | None = None,
) -> list[dict[str, Any]]:
    """Fetch the Kalimati wholesale rate list.

    Returns the parsed JSON payload as a list of records.  On unreachability
    (network error, 404, non-2xx) or malformed JSON, logs a WARNING and
    returns ``[]`` — Kalimati is a best-effort source per spec.

    Returns
    -------
    list[dict[str, Any]]
        Raw records as returned by the wrapper; empty list on any failure.
    """
    cfg = _resolve_config(config)
    url: str = cfg.kalimati_api_url
    ua: str = cfg.http_user_agent
    timeout: float = float(cfg.http_timeout_seconds)
    max_retries: int = int(cfg.http_max_retries)
    retry_base: float = float(
        getattr(cfg, "http_retry_base_delay_seconds", _RETRY_BASE_DELAY_SECONDS)
    )
    min_interval: float = float(
        getattr(cfg, "http_min_request_interval_seconds", _MIN_REQUEST_INTERVAL_SECONDS)
    )

    headers = {
        "User-Agent": ua,
        "Accept": "application/json",
    }

    transport = _build_transport()

    async with httpx.AsyncClient(
        transport=transport, timeout=timeout, headers=headers, follow_redirects=True
    ) as client:
        for attempt in range(max_retries + 1):
            if attempt > 0:
                delay = max(min_interval, retry_base * (2 ** (attempt - 1)))
                _log.info(
                    "kalimati.retry_sleep",
                    source=RATE_LIMIT_KEY,
                    attempt=attempt,
                    delay_seconds=delay,
                )
                await asyncio.sleep(delay)

            t0 = time.perf_counter()
            try:
                response = await client.get(url)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0

                _log.info(
                    "kalimati.fetch",
                    source=RATE_LIMIT_KEY,
                    url=url,
                    status=response.status_code,
                    elapsed_ms=round(elapsed_ms, 1),
                    attempt=attempt,
                    bytes=len(response.content),
                )

                if response.status_code == 404:
                    _log.warning(
                        "kalimati.unreachable_404",
                        source=RATE_LIMIT_KEY,
                        url=url,
                    )
                    return []

                if 200 <= response.status_code < 300:
                    try:
                        payload = response.json()
                    except json.JSONDecodeError as exc:
                        _log.warning(
                            "kalimati.malformed_json",
                            source=RATE_LIMIT_KEY,
                            error=repr(exc),
                            body_head=response.text[:200],
                        )
                        return []
                    # Accept either a bare list or {'data': [...]}.
                    if isinstance(payload, list):
                        return payload
                    if isinstance(payload, dict):
                        for key in ("data", "records", "items", "wholesale"):
                            if key in payload and isinstance(payload[key], list):
                                return payload[key]
                    _log.warning(
                        "kalimati.unexpected_shape",
                        source=RATE_LIMIT_KEY,
                        type=type(payload).__name__,
                    )
                    return []

                if 400 <= response.status_code < 500:
                    _log.warning(
                        "kalimati.client_error",
                        source=RATE_LIMIT_KEY,
                        status=response.status_code,
                    )
                    return []

                _log.warning(
                    "kalimati.server_error",
                    source=RATE_LIMIT_KEY,
                    status=response.status_code,
                    attempt=attempt,
                )

            except httpx.RequestError as exc:
                _log.warning(
                    "kalimati.network_error",
                    source=RATE_LIMIT_KEY,
                    error=repr(exc),
                    attempt=attempt,
                )

    # Retries exhausted — soft-fail per spec.
    _log.warning(
        "kalimati.giving_up_soft",
        source=RATE_LIMIT_KEY,
        url=url,
        attempts=max_retries + 1,
    )
    return []


# ---------------------------------------------------------------------------
# parse_kalimati_payload — pure sync
# ---------------------------------------------------------------------------


def _parse_date(raw: Any) -> date | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _parse_price(raw: Any) -> float | None:
    if raw is None:
        return None
    try:
        val = float(str(raw).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    if val <= 0:
        return None
    return val


_NAME_KEYS = ("name", "commodity", "product", "productName", "en", "englishName")
_DATE_KEYS = ("date", "created_at", "createdAt", "publishedAt")
_AVG_KEYS = ("avg", "average", "avg_price", "avgPrice", "averagePrice")
_MIN_KEYS = ("min", "min_price", "minPrice")
_MAX_KEYS = ("max", "max_price", "maxPrice")
_UNIT_KEYS = ("unit",)


def _first_present(record: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for k in keys:
        if k in record and record[k] not in (None, ""):
            return record[k]
    return None


def parse_kalimati_payload(
    records: list[dict[str, Any]],
    source_url: str,
    fetch_dt: datetime | None = None,
) -> list[ScrapedPriceFact]:
    """Filter to ginger and shape as :class:`ScrapedPriceFact` list.

    Never raises — malformed records are skipped with a WARNING log.
    """
    if fetch_dt is None:
        fetch_dt = datetime.now(tz=UTC)
    elif fetch_dt.tzinfo is None:
        fetch_dt = fetch_dt.replace(tzinfo=UTC)

    facts: list[ScrapedPriceFact] = []

    for idx, record in enumerate(records):
        if not isinstance(record, dict):
            _stdlog.warning("kalimati.skip_non_dict idx=%d", idx)
            continue

        name_raw = _first_present(record, _NAME_KEYS)
        if name_raw is None:
            continue
        name_lower = str(name_raw).lower()
        if not any(token in name_lower for token in _GINGER_NAME_TOKENS):
            continue

        event_date = _parse_date(_first_present(record, _DATE_KEYS)) or fetch_dt.date()

        avg = _parse_price(_first_present(record, _AVG_KEYS))
        min_p = _parse_price(_first_present(record, _MIN_KEYS))
        max_p = _parse_price(_first_present(record, _MAX_KEYS))

        price = avg
        note_parts = [f"kalimati record #{idx}", f"name={name_raw!r}"]
        if price is None:
            if min_p is not None and max_p is not None:
                price = (min_p + max_p) / 2.0
                note_parts.append("avg missing; used mean(min,max)")
            elif min_p is not None:
                price = min_p
                note_parts.append("avg missing; used min")
            elif max_p is not None:
                price = max_p
                note_parts.append("avg missing; used max")

        if price is None:
            _stdlog.warning(
                "kalimati.skip_no_price idx=%d name=%r", idx, name_raw
            )
            continue

        unit = str(_first_present(record, _UNIT_KEYS) or PRICE_UNIT).strip()
        # If the wrapper reports 'Rs/Kg' we normalise to canonical NPR/kg.
        if unit.lower() in ("rs/kg", "npr/kg", "rs./kg", "rs / kg"):
            unit = PRICE_UNIT

        facts.append(
            ScrapedPriceFact(
                commodity=COMMODITY_SLUG,
                grade="fresh",  # aligns with GRADE enum FRESH
                form=FORM_SLUG,
                value_numeric=price,
                unit=unit,
                location=MARKET_SLUG,
                event_date=event_date,
                fetch_datetime=fetch_dt,
                source_url=source_url,
                source_tier=SOURCE_TIER,
                confidence="medium",
                extraction_note="; ".join(note_parts),
            )
        )

    _log.info(
        "kalimati.parse_complete",
        source=RATE_LIMIT_KEY,
        source_url=source_url,
        records_scanned=len(records),
        facts_emitted=len(facts),
    )
    return facts


# ---------------------------------------------------------------------------
# Official kalimatimarket.gov.np HTML source (primary since 2026-07;
# the community wrapper API went dark and is now the fallback).
# ---------------------------------------------------------------------------


async def fetch_kalimati_official(config: Config | None = None) -> str:
    """Fetch the official Kalimati daily price page. Soft-fails to ``""``.

    Same best-effort discipline as :func:`fetch_kalimati`: any network error,
    4xx/5xx, or empty body logs a WARNING and returns an empty string.
    """
    cfg = _resolve_config(config)
    url: str = cfg.kalimati_official_url
    headers = {
        "User-Agent": cfg.http_user_agent,
        "Accept": "text/html,application/xhtml+xml",
    }
    transport = _build_transport()
    try:
        async with httpx.AsyncClient(
            transport=transport,
            timeout=float(cfg.http_timeout_seconds),
            headers=headers,
            follow_redirects=True,
        ) as client:
            response = await client.get(url)
            _log.info(
                "kalimati.fetch_official",
                source=RATE_LIMIT_KEY,
                url=url,
                status=response.status_code,
                bytes=len(response.content),
            )
            if 200 <= response.status_code < 300 and response.text.strip():
                return response.text
            _log.warning(
                "kalimati.official_bad_status",
                source=RATE_LIMIT_KEY,
                url=url,
                status=response.status_code,
            )
    except httpx.RequestError as exc:
        _log.warning(
            "kalimati.official_network_error",
            source=RATE_LIMIT_KEY,
            url=url,
            error=repr(exc),
        )
    return ""


def _parse_devanagari_price(raw: str) -> float | None:
    """Parse a price cell like ``रू १,०००.००`` (or plain ASCII) to float."""
    if raw is None:
        return None
    text = str(raw).translate(_DEVANAGARI_DIGITS)
    cleaned = "".join(ch for ch in text if ch.isdigit() or ch == ".")
    if not cleaned or cleaned == ".":
        return None
    try:
        val = float(cleaned)
    except ValueError:
        return None
    return val if val > 0 else None


def parse_kalimati_html(
    html: str,
    source_url: str,
    fetch_dt: datetime | None = None,
) -> list[ScrapedPriceFact]:
    """Parse the official Kalimati price table, filtered to ginger.

    The page renders ``<table id="commodityPriceParticular">`` with columns
    कृषि उपज (commodity) | ईकाइ (unit) | न्यूनतम (min) | अधिकतम (max) |
    औसत (avg), all prices in Devanagari numerals.  Never raises — a missing
    table or malformed rows log a WARNING and yield an empty/partial list.
    """
    from bs4 import BeautifulSoup

    if fetch_dt is None:
        fetch_dt = datetime.now(tz=UTC)
    elif fetch_dt.tzinfo is None:
        fetch_dt = fetch_dt.replace(tzinfo=UTC)

    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", id="commodityPriceParticular") or soup.find("table")
    if table is None:
        _log.warning(
            "kalimati.official_table_missing",
            source=RATE_LIMIT_KEY,
            source_url=source_url,
        )
        return []

    facts: list[ScrapedPriceFact] = []
    for idx, row in enumerate(table.find_all("tr")):
        cells = row.find_all("td")
        if len(cells) < 5:
            continue
        name_raw = cells[0].get_text(strip=True)
        name_lower = name_raw.lower()
        if not any(tok in name_lower or tok in name_raw for tok in _GINGER_NAME_TOKENS):
            continue

        min_p = _parse_devanagari_price(cells[2].get_text(strip=True))
        max_p = _parse_devanagari_price(cells[3].get_text(strip=True))
        avg_p = _parse_devanagari_price(cells[4].get_text(strip=True))

        price = avg_p
        note_parts = [f"kalimati official row {idx}", f"name={name_raw!r}"]
        if price is None and min_p is not None and max_p is not None:
            price = (min_p + max_p) / 2.0
            note_parts.append("avg missing; used mean(min,max)")
        if price is None:
            _stdlog.warning(
                "kalimati.official_skip_no_price idx=%d name=%r", idx, name_raw
            )
            continue

        facts.append(
            ScrapedPriceFact(
                commodity=COMMODITY_SLUG,
                grade="fresh",
                form=FORM_SLUG,
                value_numeric=price,
                unit=PRICE_UNIT,
                location=MARKET_SLUG,
                event_date=fetch_dt.date(),
                fetch_datetime=fetch_dt,
                source_url=source_url,
                source_tier=OFFICIAL_SOURCE_TIER,
                confidence="high",
                extraction_note="; ".join(note_parts),
            )
        )

    _log.info(
        "kalimati.official_parse_complete",
        source=RATE_LIMIT_KEY,
        source_url=source_url,
        facts_emitted=len(facts),
    )
    return facts


# ---------------------------------------------------------------------------
# One-shot convenience
# ---------------------------------------------------------------------------


async def fetch_and_parse(config: Config | None = None) -> list[ScrapedPriceFact]:
    """Fetch + filter + shape into ScrapedPriceFact list. Never raises.

    Tries the official kalimatimarket.gov.np page first (Tier-1); falls back
    to the community wrapper API (Tier-2) when the official page yields
    nothing.
    """
    cfg = _resolve_config(config)
    fetch_dt = datetime.now(UTC)

    html = await fetch_kalimati_official(config=cfg)
    if html:
        facts = parse_kalimati_html(
            html, source_url=cfg.kalimati_official_url, fetch_dt=fetch_dt
        )
        if facts:
            return facts
        _log.warning("kalimati.official_no_ginger_rows", source=RATE_LIMIT_KEY)

    records = await fetch_kalimati(config=cfg)
    if not records:
        return []
    return parse_kalimati_payload(
        records, source_url=cfg.kalimati_api_url, fetch_dt=fetch_dt
    )


__all__ = [
    "RATE_LIMIT_KEY",
    "SOURCE_TIER",
    "OFFICIAL_SOURCE_TIER",
    "COMMODITY_SLUG",
    "FORM_SLUG",
    "MARKET_SLUG",
    "PRICE_UNIT",
    "fetch_kalimati",
    "fetch_kalimati_official",
    "parse_kalimati_payload",
    "parse_kalimati_html",
    "fetch_and_parse",
]
