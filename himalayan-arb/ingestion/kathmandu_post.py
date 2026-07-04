"""Kathmandu Post RSS — commodity-mention news ingestion.

Fetches https://kathmandupost.com/rss (main feed) and emits an
:class:`~ingestion.schemas.ArticleClaim` for every entry whose title or
summary mentions any of the tracked commodity keywords.  DOES NOT produce
``ScrapedPriceFact`` records — those come from Unit 4's LLM extractor
(Sprint 3) which will consume the ``articles`` table this module populates.

Rate-limit discipline
---------------------
* One HTTP request per invocation.
* Shared httpx retry/backoff/UA settings with the Spices Board scraper.
* Failures raise :class:`~shared.exceptions.IngestionError`; this feed is
  Tier-2 but its absence would break the LLM extraction pipeline so we do
  NOT silently swallow errors here.

Testability
-----------
* Feed content is parsed by :mod:`feedparser`, a pure Python library that
  accepts already-fetched bytes/strings.  ``parse_rss_bytes`` is a
  sync-only pure function that unit tests exercise directly against
  ``tests/fixtures/kathmandu_post_sample.xml``.
* The httpx transport goes through :func:`_build_transport`, so tests
  swap in :class:`httpx.MockTransport`.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import feedparser
import httpx

from ingestion.schemas import ArticleClaim
from shared.exceptions import IngestionError
from shared.logging import get_logger

if TYPE_CHECKING:
    from shared.config import Config

# ---------------------------------------------------------------------------
# Module-level constants
# ---------------------------------------------------------------------------

RATE_LIMIT_KEY: str = "kathmandu_post"
SOURCE_NAME: str = "kathmandu_post"
SOURCE_TIER: int = 2

# Commodity keyword filter — case-insensitive substring match on title+summary.
# ``alaichi`` (large cardamom in Nepali), ``aduwa`` (ginger), ``amriso``/
# ``kucho``/``broom grass`` for broom-grass mentions.
COMMODITY_KEYWORDS: tuple[str, ...] = (
    "cardamom",
    "alaichi",
    "ginger",
    "aduwa",
    "amriso",
    "kucho",
    "broom grass",
)

_RETRY_BASE_DELAY_SECONDS: float = 1.0
_MIN_REQUEST_INTERVAL_SECONDS: float = 2.0

_log = get_logger(__name__)
_stdlog = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Transport / config seams (parallels spices_board / agmarknet)
# ---------------------------------------------------------------------------


def _build_transport() -> httpx.AsyncBaseTransport:
    """Factory for the underlying httpx transport. Overridden in tests."""
    return httpx.AsyncHTTPTransport(retries=0)


def _resolve_config(config: "Config | None") -> "Config":
    if config is not None:
        return config
    from shared.config import Config as _Config  # noqa: N813

    return _Config()


# ---------------------------------------------------------------------------
# fetch_kathmandu_post — async HTTP
# ---------------------------------------------------------------------------


async def fetch_kathmandu_post(config: "Config | None" = None) -> bytes:
    """Fetch the Kathmandu Post RSS feed. Returns raw bytes.

    Uses the shared httpx retry/backoff/UA policy.  Raises
    :class:`IngestionError` on 4xx (permanent) or exhausted retries.
    """
    cfg = _resolve_config(config)
    url: str = cfg.kathmandu_post_rss_url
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
        "Accept": "application/rss+xml, application/xml, text/xml",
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
                    "kathmandu_post.retry_sleep",
                    source=RATE_LIMIT_KEY,
                    attempt=attempt,
                    delay_seconds=delay,
                )
                await asyncio.sleep(delay)

            t0 = time.perf_counter()
            try:
                response = await client.get(url)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                last_status = response.status_code

                _log.info(
                    "kathmandu_post.fetch",
                    source=RATE_LIMIT_KEY,
                    url=url,
                    status=response.status_code,
                    elapsed_ms=round(elapsed_ms, 1),
                    attempt=attempt,
                    bytes=len(response.content),
                )

                if 200 <= response.status_code < 300:
                    return response.content

                if 400 <= response.status_code < 500:
                    raise IngestionError(
                        f"Kathmandu Post fetch returned client error {response.status_code}",
                        context={
                            "source": RATE_LIMIT_KEY,
                            "url": url,
                            "status": response.status_code,
                        },
                    )

                _log.warning(
                    "kathmandu_post.fetch_server_error",
                    source=RATE_LIMIT_KEY,
                    status=response.status_code,
                    attempt=attempt,
                )

            except httpx.RequestError as exc:
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                last_exc = exc
                _log.warning(
                    "kathmandu_post.fetch_network_error",
                    source=RATE_LIMIT_KEY,
                    error=repr(exc),
                    elapsed_ms=round(elapsed_ms, 1),
                    attempt=attempt,
                )

    raise IngestionError(
        "Kathmandu Post fetch failed after all retries",
        context={
            "source": RATE_LIMIT_KEY,
            "url": url,
            "attempts": max_retries + 1,
            "last_status": last_status,
            "last_error": repr(last_exc) if last_exc else None,
        },
    )


# ---------------------------------------------------------------------------
# parse_rss_bytes — pure sync
# ---------------------------------------------------------------------------


def _text_hash(title: str, summary: str) -> str:
    """Lowercase sha256 hex of ``title + '\\n' + summary``."""
    blob = f"{title}\n{summary}".encode("utf-8", errors="replace")
    return hashlib.sha256(blob).hexdigest()


def _entry_published_dt(entry) -> datetime | None:  # type: ignore[no-untyped-def]
    """Best-effort UTC datetime extraction from a feedparser entry."""
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        tm = getattr(entry, attr, None)
        if tm is None:
            continue
        try:
            return datetime(*tm[:6], tzinfo=UTC)
        except (TypeError, ValueError):
            continue
    return None


def _find_matches(text: str) -> list[str]:
    lower = text.lower()
    return [k for k in COMMODITY_KEYWORDS if k in lower]


def parse_rss_bytes(
    raw: bytes | str,
    fetch_dt: datetime | None = None,
) -> list[ArticleClaim]:
    """Parse an RSS payload and return one :class:`ArticleClaim` per match.

    Matching rule: any of :data:`COMMODITY_KEYWORDS` appears (substring,
    case-insensitive) in the title or summary. Non-matching entries are
    dropped silently.

    Parameters
    ----------
    raw:
        The RSS bytes/string as returned by :func:`fetch_kathmandu_post`.
    fetch_dt:
        UTC timestamp of the fetch. Defaults to now-UTC.

    Returns
    -------
    list[ArticleClaim]
        Zero or more claims. Empty is a valid outcome (no matches today).
    """
    if fetch_dt is None:
        fetch_dt = datetime.now(tz=UTC)
    elif fetch_dt.tzinfo is None:
        fetch_dt = fetch_dt.replace(tzinfo=UTC)

    parsed = feedparser.parse(raw)
    entries = getattr(parsed, "entries", []) or []
    if getattr(parsed, "bozo", 0) and getattr(parsed, "bozo_exception", None):
        # feedparser returns bozo=True on malformed XML, but it still emits
        # what entries it could recover. Log and continue — this is a
        # feedparser convention, not a fatal error.
        _log.warning(
            "kathmandu_post.parse_bozo",
            source=SOURCE_NAME,
            error=repr(parsed.bozo_exception),
            entries_recovered=len(entries),
        )

    claims: list[ArticleClaim] = []
    seen_urls: set[str] = set()

    for idx, entry in enumerate(entries):
        title = (getattr(entry, "title", None) or "").strip()
        summary = (getattr(entry, "summary", None) or "").strip()
        link = (getattr(entry, "link", None) or "").strip()

        if not title or not link:
            _stdlog.warning(
                "kathmandu_post.skip_incomplete_entry idx=%d title=%r link=%r",
                idx,
                title,
                link,
            )
            continue

        matches = _find_matches(f"{title} {summary}")
        if not matches:
            continue

        if link in seen_urls:
            _log.debug("kathmandu_post.duplicate_link_in_feed", link=link)
            continue
        seen_urls.add(link)

        claims.append(
            ArticleClaim(
                source_url=link,
                title=title,
                summary=summary or None,
                published_date=_entry_published_dt(entry),
                matched_keywords=sorted(matches),
                raw_text_hash=_text_hash(title, summary),
                fetched_at=fetch_dt,
                source_name=SOURCE_NAME,
            )
        )

    _log.info(
        "kathmandu_post.parse_complete",
        source=SOURCE_NAME,
        entries_scanned=len(entries),
        claims_emitted=len(claims),
    )
    return claims


# ---------------------------------------------------------------------------
# One-shot convenience — fetch + parse
# ---------------------------------------------------------------------------


async def fetch_and_filter(config: "Config | None" = None) -> list[ArticleClaim]:
    """Fetch the feed and return commodity-matched :class:`ArticleClaim`s.

    This is the entry point the orchestrator (``scripts/run_ingestion.py``)
    and scheduler call.
    """
    fetch_dt = datetime.now(UTC)
    raw = await fetch_kathmandu_post(config=config)
    return parse_rss_bytes(raw, fetch_dt=fetch_dt)


__all__ = [
    "RATE_LIMIT_KEY",
    "SOURCE_NAME",
    "SOURCE_TIER",
    "COMMODITY_KEYWORDS",
    "fetch_kathmandu_post",
    "parse_rss_bytes",
    "fetch_and_filter",
]
