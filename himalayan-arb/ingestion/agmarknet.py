"""Agmarknet (data.gov.in) — ginger price ingestion.

Fetches from the ``Variety-wise Daily Market Prices Data of Commodity``
resource on data.gov.in and emits :class:`~ingestion.schemas.ScrapedPriceFact`
rows for green ginger arrivals in the Nepal-border-adjacent Indian states
of Bihar, West Bengal, and Assam.

Key sourcing
------------
Uses ``config.agmarknet_api_key`` (a :class:`pydantic.SecretStr`).  If the
key is unset — the MVP-Zero state — every call raises
:class:`~shared.exceptions.IngestionError` with a message that points the
operator at ``SETUP.md``.

Rate-limit discipline
---------------------
* Exactly one outbound request per invocation (data.gov.in is generous but
  we stay under 10 requests/hour easily).
* Standard httpx timeout + retry-with-backoff shared with the Spices Board
  scraper — 5xx are retried, 4xx bail immediately (a 401 means the key is
  wrong; retries won't help).

Testability
-----------
The HTTP client is built via :func:`_build_transport`, which tests replace
with :class:`httpx.MockTransport`.  ``parse_agmarknet_payload`` is a pure
sync function operating on a Python dict — fully testable from
``tests/fixtures/agmarknet_sample.json`` with zero network I/O.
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
from shared.exceptions import IngestionError
from shared.logging import get_logger

if TYPE_CHECKING:
    from shared.config import Config

# ---------------------------------------------------------------------------
# Module-level constants
# ---------------------------------------------------------------------------

RATE_LIMIT_KEY: str = "agmarknet"
SOURCE_TIER: int = 1
COMMODITY_SLUG: str = "ginger"
GRADE_SLUG: str = "fresh"  # data.gov.in reports 'Ginger(Green)' = fresh green ginger
FORM_SLUG: str = "fresh"
PRICE_UNIT: str = "INR/quintal"
"""Agmarknet reports modal price per quintal (100 kg)."""

# Border-adjacent Indian states we filter to (Nepal-adjacent).
_TARGET_STATES: frozenset[str] = frozenset({"bihar", "west bengal", "assam"})
_TARGET_COMMODITIES: frozenset[str] = frozenset({"ginger(green)", "ginger (green)", "ginger"})

_RETRY_BASE_DELAY_SECONDS: float = 1.0
_MIN_REQUEST_INTERVAL_SECONDS: float = 2.0
_DEFAULT_LIMIT: int = 100

_log = get_logger(__name__)
_stdlog = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config / transport seams (parallels ingestion.spices_board)
# ---------------------------------------------------------------------------


def _build_transport() -> httpx.AsyncBaseTransport:
    """Factory for the underlying httpx transport. Overridden in tests."""
    return httpx.AsyncHTTPTransport(retries=0)


def _resolve_config(config: "Config | None") -> "Config":
    if config is not None:
        return config
    from shared.config import Config as _Config  # noqa: N813

    return _Config()


def _require_api_key(config: "Config") -> str:
    """Return the plaintext API key or raise a clear IngestionError."""
    key_obj = config.agmarknet_api_key
    if key_obj is None:
        raise IngestionError(
            "AGMARKNET_API_KEY not set — register free at https://data.gov.in "
            "and add to .env; see SETUP.md",
            context={"source": RATE_LIMIT_KEY, "setup_doc": "SETUP.md"},
        )
    return key_obj.get_secret_value()


# ---------------------------------------------------------------------------
# fetch_agmarknet — async HTTP
# ---------------------------------------------------------------------------


async def fetch_agmarknet(
    config: "Config | None" = None,
    limit: int = _DEFAULT_LIMIT,
) -> dict[str, Any]:
    """Fetch the Agmarknet JSON payload.

    Emits exactly one outbound request per invocation.

    Parameters
    ----------
    config:
        Optional :class:`shared.config.Config`.  Defaults to a fresh instance.
    limit:
        Number of records to request (data.gov.in supports up to a few
        thousand per call; 100 is enough for a daily poll).

    Returns
    -------
    dict[str, Any]
        The full parsed JSON payload from data.gov.in.

    Raises
    ------
    IngestionError
        If the API key is unset, if all retries are exhausted, or if the
        response is not valid JSON.
    """
    cfg = _resolve_config(config)
    api_key = _require_api_key(cfg)

    base_url: str = cfg.agmarknet_base_url
    ua: str = cfg.http_user_agent
    timeout: float = float(cfg.http_timeout_seconds)
    max_retries: int = int(cfg.http_max_retries)
    retry_base: float = float(
        getattr(cfg, "http_retry_base_delay_seconds", _RETRY_BASE_DELAY_SECONDS)
    )
    min_interval: float = float(
        getattr(cfg, "http_min_request_interval_seconds", _MIN_REQUEST_INTERVAL_SECONDS)
    )

    params = {
        "api-key": api_key,
        "format": "json",
        "limit": str(limit),
    }
    headers = {
        "User-Agent": ua,
        "Accept": "application/json",
    }

    transport = _build_transport()
    last_status: int | None = None
    last_exc: BaseException | None = None

    async with httpx.AsyncClient(
        transport=transport, timeout=timeout, headers=headers, follow_redirects=True
    ) as client:
        for attempt in range(max_retries + 1):
            if attempt > 0:
                delay = max(min_interval, retry_base * (2 ** (attempt - 1)))
                _log.info(
                    "agmarknet.retry_sleep",
                    source=RATE_LIMIT_KEY,
                    attempt=attempt,
                    delay_seconds=delay,
                )
                await asyncio.sleep(delay)

            t0 = time.perf_counter()
            try:
                response = await client.get(base_url, params=params)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                last_status = response.status_code

                # NB: never log ``params`` — it contains the API key.
                _log.info(
                    "agmarknet.fetch",
                    source=RATE_LIMIT_KEY,
                    url=base_url,
                    status=response.status_code,
                    elapsed_ms=round(elapsed_ms, 1),
                    attempt=attempt,
                    bytes=len(response.content),
                )

                if 200 <= response.status_code < 300:
                    try:
                        return response.json()
                    except json.JSONDecodeError as jexc:
                        raise IngestionError(
                            "Agmarknet response was not valid JSON",
                            context={
                                "source": RATE_LIMIT_KEY,
                                "status": response.status_code,
                                "body_head": response.text[:200],
                            },
                        ) from jexc

                if 400 <= response.status_code < 500:
                    raise IngestionError(
                        f"Agmarknet fetch returned client error {response.status_code}",
                        context={
                            "source": RATE_LIMIT_KEY,
                            "status": response.status_code,
                            "attempt": attempt,
                        },
                    )

                _log.warning(
                    "agmarknet.fetch_server_error",
                    source=RATE_LIMIT_KEY,
                    status=response.status_code,
                    attempt=attempt,
                    remaining_attempts=max_retries - attempt,
                )

            except httpx.RequestError as exc:
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                last_exc = exc
                _log.warning(
                    "agmarknet.fetch_network_error",
                    source=RATE_LIMIT_KEY,
                    error=repr(exc),
                    elapsed_ms=round(elapsed_ms, 1),
                    attempt=attempt,
                    remaining_attempts=max_retries - attempt,
                )

    raise IngestionError(
        "Agmarknet fetch failed after all retries",
        context={
            "source": RATE_LIMIT_KEY,
            "attempts": max_retries + 1,
            "last_status": last_status,
            "last_error": repr(last_exc) if last_exc else None,
        },
    )


# ---------------------------------------------------------------------------
# parse_agmarknet_payload — pure sync
# ---------------------------------------------------------------------------

# Recognised keys — data.gov.in field names have historically been lower-snake.
_STATE_KEYS = ("state", "state_name", "state.keyword")
_COMMODITY_KEYS = ("commodity", "commodity_name", "commodity.keyword")
_MARKET_KEYS = ("market", "market_name")
_DATE_KEYS = ("arrival_date", "arrivaldate", "price_date")
_MODAL_PRICE_KEYS = ("modal_price", "modal_x0020_price", "modalprice")
_MIN_PRICE_KEYS = ("min_price", "minprice", "min_x0020_price")
_MAX_PRICE_KEYS = ("max_price", "maxprice", "max_x0020_price")

_AGMARKNET_DATE_FORMATS = (
    "%d/%m/%Y",
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d-%b-%Y",
)


def _first_present(record: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for k in keys:
        if k in record and record[k] not in (None, ""):
            return record[k]
    return None


def _parse_date(raw: Any) -> date | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    for fmt in _AGMARKNET_DATE_FORMATS:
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


def parse_agmarknet_payload(
    payload: dict[str, Any],
    source_url: str,
    fetch_dt: datetime | None = None,
) -> list[ScrapedPriceFact]:
    """Filter and shape the Agmarknet JSON payload into ``ScrapedPriceFact``s.

    Filters:
      * commodity in ``{ginger(green), ginger}``
      * state in ``{bihar, west bengal, assam}``
      * modal_price > 0

    Falls back to min_price if modal is missing, and to max_price if both
    missing (always noting which fallback fired in ``extraction_note``).

    Parameters
    ----------
    payload:
        The full JSON dict returned by :func:`fetch_agmarknet`.
    source_url:
        The URL the data was fetched from (attribution).
    fetch_dt:
        UTC timestamp of the fetch. Defaults to now-UTC.

    Returns
    -------
    list[ScrapedPriceFact]
        One fact per matching record.  Never raises for missing keys — a
        malformed record is skipped with a WARNING log.
    """
    if fetch_dt is None:
        fetch_dt = datetime.now(tz=UTC)
    elif fetch_dt.tzinfo is None:
        fetch_dt = fetch_dt.replace(tzinfo=UTC)

    records = payload.get("records", [])
    if not isinstance(records, list):
        _log.warning(
            "agmarknet.parse.no_records",
            source=RATE_LIMIT_KEY,
            payload_keys=list(payload.keys()),
        )
        return []

    facts: list[ScrapedPriceFact] = []

    for idx, record in enumerate(records):
        if not isinstance(record, dict):
            _stdlog.warning(
                "agmarknet.skip_non_dict_record idx=%d type=%s",
                idx,
                type(record).__name__,
            )
            continue

        commodity_raw = _first_present(record, _COMMODITY_KEYS)
        state_raw = _first_present(record, _STATE_KEYS)
        market_raw = _first_present(record, _MARKET_KEYS)
        date_raw = _first_present(record, _DATE_KEYS)

        if commodity_raw is None or state_raw is None:
            _log.debug(
                "agmarknet.skip_missing_keys",
                source=RATE_LIMIT_KEY,
                idx=idx,
            )
            continue

        commodity_norm = str(commodity_raw).strip().lower()
        state_norm = str(state_raw).strip().lower()

        if commodity_norm not in _TARGET_COMMODITIES:
            continue
        if state_norm not in _TARGET_STATES:
            continue

        event_date = _parse_date(date_raw)
        if event_date is None:
            _stdlog.warning(
                "agmarknet.skip_unparseable_date idx=%d raw=%r", idx, date_raw
            )
            continue

        modal = _parse_price(_first_present(record, _MODAL_PRICE_KEYS))
        min_p = _parse_price(_first_present(record, _MIN_PRICE_KEYS))
        max_p = _parse_price(_first_present(record, _MAX_PRICE_KEYS))

        price = modal
        note_parts = [f"agmarknet record #{idx}", f"state={state_norm}"]
        if price is None:
            if min_p is not None and max_p is not None:
                price = (min_p + max_p) / 2.0
                note_parts.append("modal_price missing; used mean(min,max)")
            elif min_p is not None:
                price = min_p
                note_parts.append("modal_price missing; used min_price")
            elif max_p is not None:
                price = max_p
                note_parts.append("modal_price missing; used max_price")

        if price is None:
            _stdlog.warning(
                "agmarknet.skip_no_usable_price idx=%d record=%s",
                idx,
                {k: record.get(k) for k in (*_MODAL_PRICE_KEYS, *_MIN_PRICE_KEYS)},
            )
            continue

        market_slug = (
            str(market_raw).strip().lower().replace(" ", "_") if market_raw else state_norm
        )

        facts.append(
            ScrapedPriceFact(
                commodity=COMMODITY_SLUG,
                grade=GRADE_SLUG,
                form=FORM_SLUG,
                value_numeric=price,
                unit=PRICE_UNIT,
                location=market_slug,
                event_date=event_date,
                fetch_datetime=fetch_dt,
                source_url=source_url,
                source_tier=SOURCE_TIER,
                confidence="high",
                extraction_note="; ".join(note_parts),
            )
        )

    _log.info(
        "agmarknet.parse_complete",
        source=RATE_LIMIT_KEY,
        source_url=source_url,
        records_scanned=len(records),
        facts_emitted=len(facts),
    )
    return facts


__all__ = [
    "RATE_LIMIT_KEY",
    "SOURCE_TIER",
    "COMMODITY_SLUG",
    "GRADE_SLUG",
    "FORM_SLUG",
    "PRICE_UNIT",
    "fetch_agmarknet",
    "parse_agmarknet_payload",
]
