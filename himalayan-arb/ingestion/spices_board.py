"""Spices Board India — daily large-cardamom price scraper.

.. warning::
   This source should be fetched **at most 24 times per day**. The page is
   updated daily; more frequent polling adds no value and burdens a public
   Government-of-India endpoint. The 24x/day cap is also enforced at the
   config layer (:attr:`shared.config.Config.rate_limit_per_domain_per_hour`).

Two exports:

* :func:`fetch_spices_board` — async HTTP fetch with polite retry.
* :func:`parse_spices_board_html` — synchronous, pure function; testable
  entirely from fixtures without any network I/O.

Both raise :class:`shared.exceptions.IngestionError` on unrecoverable failure.
Neither ever fabricates a price. Empty / dash / non-numeric cells are skipped
with a structured warning so the downstream store never sees phantom rows.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

import httpx
from bs4 import BeautifulSoup, Tag

from ingestion.schemas import ScrapedPriceFact
from shared.exceptions import IngestionError
from shared.logging import get_logger

if TYPE_CHECKING:
    from shared.config import Config

# ---------------------------------------------------------------------------
# Module-level constants (tunable via getattr(config, ...) or monkeypatch)
# ---------------------------------------------------------------------------

RATE_LIMIT_KEY: str = "spices_board"
"""Domain key for rate-limit tracking (P5's scheduler uses this)."""

SOURCE_TIER: int = 1
"""Spices Board India is a Tier-1 (primary official) source."""

COMMODITY_SLUG: str = "large_cardamom"
"""Canonical commodity slug for MVP-Zero. Matches P2 `price_facts.commodity`."""

PRICE_UNIT: str = "INR/kg"
"""Spices Board reports domestic daily prices in INR per kilogram."""

_RETRY_BASE_DELAY_SECONDS: float = 1.0
"""Base for exponential backoff between retries. Overridable per Config."""

_MIN_REQUEST_INTERVAL_SECONDS: float = 2.0
"""Defensive floor between retries in a single run (complements 24x/day cap)."""

_KNOWN_MARKETS: frozenset[str] = frozenset({"siliguri", "gangtok", "singtam"})
"""Canonical Sikkim / Darjeeling India-side large-cardamom auction centres.

Anything outside this set is still emitted — just lowercased raw with a note.
"""

# Regex to strip currency symbols, commas, and stray whitespace from prices.
_PRICE_RE = re.compile(r"[^\d.]+")
# Recognises typical "empty cell" markers Spices Board uses.
_EMPTY_MARKERS: frozenset[str] = frozenset({"", "-", "--", "n/a", "na", "nil", "—"})

_log = get_logger(__name__)
# Stdlib logger for pytest caplog visibility (structlog uses PrintLoggerFactory).
_stdlog = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# HTTP client seam (allows tests to inject httpx.MockTransport without changing
# the public signature of `fetch_spices_board`)
# ---------------------------------------------------------------------------


def _build_transport() -> httpx.AsyncBaseTransport:
    """Factory for the underlying httpx transport. Overridden in tests."""
    return httpx.AsyncHTTPTransport(retries=0)


# ---------------------------------------------------------------------------
# Config resolution (lazy — Config comes from shared.config, owned by P1)
# ---------------------------------------------------------------------------


def _resolve_config(config: Config | None) -> Config:
    if config is not None:
        return config
    # Lazy import so this module never crash-imports if shared isn't ready.
    from shared.config import Config as _Config  # noqa: N813

    return _Config()


# ---------------------------------------------------------------------------
# fetch_spices_board  (async)
# ---------------------------------------------------------------------------


async def fetch_spices_board(
    config: Config | None = None, url: str | None = None
) -> str:
    """Fetch the Spices Board India daily cardamom price page.

    Returns the raw HTML body as a string. Rate-limit-polite:

    * Honours ``config.http_timeout_seconds``.
    * Sends an explicit ``User-Agent`` header from ``config.http_user_agent`` —
      NOT spoofed to look like a browser; we identify honestly as an aggregator.
    * Retries up to ``config.http_max_retries`` on 5xx and connection errors
      with exponential backoff (floor 2s per attempt).

    Parameters
    ----------
    config:
        Optional :class:`shared.config.Config` override. If ``None`` a fresh
        :class:`~shared.config.Config` is instantiated (reads env / .env).
    url:
        Optional URL override (e.g. an archive pagination URL like
        ``...daily-price-large.html?page=3``). Defaults to
        ``config.spices_board_daily_url``.

    Raises
    ------
    IngestionError
        If all retry attempts fail, or on any 4xx response (client error is
        not retryable — indicates a URL/UA/auth problem to fix in config).
    """
    cfg = _resolve_config(config)
    if url is None:
        url = cfg.spices_board_daily_url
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
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-IN,en;q=0.9",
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
                    "spices_board.retry_sleep",
                    attempt=attempt,
                    delay_seconds=delay,
                    url=url,
                )
                await asyncio.sleep(delay)

            t0 = time.perf_counter()
            try:
                response = await client.get(url)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                last_status = response.status_code

                _log.info(
                    "spices_board.fetch",
                    url=url,
                    status=response.status_code,
                    elapsed_ms=round(elapsed_ms, 1),
                    attempt=attempt,
                    bytes=len(response.content),
                )

                if 200 <= response.status_code < 300:
                    return response.text

                if 400 <= response.status_code < 500:
                    # Client error — not retryable. Bail immediately.
                    raise IngestionError(
                        f"Spices Board fetch returned client error {response.status_code}",
                        context={
                            "url": url,
                            "status": response.status_code,
                            "attempt": attempt,
                        },
                    )

                # 5xx — fall through to retry loop.
                _log.warning(
                    "spices_board.fetch_server_error",
                    url=url,
                    status=response.status_code,
                    attempt=attempt,
                    remaining_attempts=max_retries - attempt,
                )

            except httpx.RequestError as exc:  # network / timeout / DNS
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                last_exc = exc
                _log.warning(
                    "spices_board.fetch_network_error",
                    url=url,
                    error=repr(exc),
                    elapsed_ms=round(elapsed_ms, 1),
                    attempt=attempt,
                    remaining_attempts=max_retries - attempt,
                )

    # Retries exhausted.
    raise IngestionError(
        "Spices Board fetch failed after all retries",
        context={
            "url": url,
            "attempts": max_retries + 1,
            "last_status": last_status,
            "last_error": repr(last_exc) if last_exc else None,
        },
    )


# ---------------------------------------------------------------------------
# parse_spices_board_html  (sync, pure)
# ---------------------------------------------------------------------------

# Header keywords used to identify the target table (case-insensitive substring).
_LARGE_CARDAMOM_KEYWORDS = ("large cardamom", "cardamom (large)")

# Marker text identifying the post-2026 "Auction Price Archive" long-format
# table on daily-price-large.html (one row per Sno/date/market/type/price).
_AUCTION_ARCHIVE_MARKER = "daily auction price of large cardamom"
_AUCTION_HEADER_TOKENS = ("date of auction", "price")
_BADADANA_KEYWORDS = ("bada dana", "badadana", "large")
_CHOTADANA_KEYWORDS = ("chota dana", "chotadana", "small")

# Date formats we've seen on the Spices Board site (defensive list).
_DATE_FORMATS = (
    "%d-%b-%Y",  # 03-Jul-2026
    "%d/%m/%Y",  # 03/07/2026
    "%Y-%m-%d",  # 2026-07-03
    "%d %B %Y",  # 03 July 2026
    "%d-%m-%Y",  # 03-07-2026
)


def _classify_grade(header_text: str) -> tuple[str, str | None]:
    """Return ``(grade_slug, note)`` for a column header.

    ``note`` is ``None`` when the grade is recognised; when it falls back to
    ``'unspecified'`` the note carries the raw header text so downstream QA
    can decide whether to extend the mapping.
    """
    normalized = header_text.strip().lower()

    # Check chotadana FIRST because 'chota dana' also contains 'dana' and
    # 'small' would be a broader match; also 'large' appears in headers like
    # "Large Cardamom - Bada Dana" so we prefer the more specific token.
    if any(k in normalized for k in _CHOTADANA_KEYWORDS if k != "small"):
        return "chotadana", None
    if any(k in normalized for k in _BADADANA_KEYWORDS if k != "large"):
        return "badadana", None
    # Fall back to the broader tokens only if the specific ones didn't hit.
    if "small" in normalized and "cardamom" not in normalized:
        return "chotadana", None
    if "large" in normalized and "cardamom" not in normalized:
        return "badadana", None

    return "unspecified", f"unrecognized grade header: {header_text!r}"


def _classify_market(raw: str) -> str:
    """Canonicalise a market/auction-centre name to a lowercase slug."""
    slug = raw.strip().lower()
    # Collapse internal whitespace so "Auction Centre" style variants normalise.
    slug = re.sub(r"\s+", "_", slug)
    return slug


def _parse_price(raw: str) -> float | None:
    """Parse a price cell to float, or ``None`` if empty/dash/non-numeric.

    Never fabricates: an unparseable cell returns ``None`` and the caller
    logs a warning + skips the row.
    """
    if raw is None:
        return None
    text = raw.strip()
    if text.lower() in _EMPTY_MARKERS:
        return None
    # Strip commas, currency symbols, unit suffixes ("Rs.", "INR", "/kg").
    cleaned = _PRICE_RE.sub("", text)
    if not cleaned or cleaned == ".":
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if value <= 0:
        return None
    return value


def _extract_page_date(soup: BeautifulSoup) -> tuple[date | None, str | None]:
    """Try to find a report date on the page. Returns ``(date_or_None, note)``.

    The Spices Board page usually renders a "Report date: DD-Mon-YYYY" line
    near the top. We scan visible text for anything matching our known
    date formats. If nothing matches, caller falls back to ``fetch_dt.date()``.
    """
    # Get first 500 chars of visible text — cheap heuristic.
    text = " ".join(soup.stripped_strings)[:1000]
    for fmt in _DATE_FORMATS:
        # Try each token-ish candidate.
        for token in re.findall(r"[\d]{1,4}[-/ ][A-Za-z0-9]{1,9}[-/ ][\d]{2,4}", text):
            try:
                return datetime.strptime(token.strip(), fmt).date(), None
            except ValueError:
                continue
    return None, "page date not found; used fetch_datetime.date() as fallback"


def _parse_row_date(raw: str) -> date | None:
    """Parse a per-row auction date cell (e.g. ``09-Jul-2026``) or ``None``."""
    text = raw.strip()
    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _find_auction_archive_table(soup: BeautifulSoup) -> Tag | None:
    """Locate the long-format Auction Price Archive table (post-2026 layout).

    The Spices Board split cardamom prices onto ``daily-price-large.html``,
    which renders a single table titled "Daily Auction Price of Large
    Cardamom" with columns Sno | Date of Auction | Market | Type | Price.
    """
    for table in soup.find_all("table"):
        text = table.get_text(" ", strip=True).lower()
        if _AUCTION_ARCHIVE_MARKER in text:
            return table
        if all(tok in text for tok in _AUCTION_HEADER_TOKENS):
            heading = table.find_previous(["h1", "h2", "h3"])
            if heading and "large cardamom" in heading.get_text(strip=True).lower():
                return table
    return None


def _parse_auction_archive_rows(
    table: Tag,
    source_url: str,
    fetch_dt: datetime,
) -> list[ScrapedPriceFact]:
    """Parse long-format archive rows into facts (one fact per table row).

    Data rows are identified positionally: >= 5 cells with an integer serial
    number in the first cell.  Header/title rows fail that test and are
    skipped without warnings; genuinely malformed data rows (bad date, bad
    price, unknown grade) are skipped WITH a warning so QA can follow up.
    """
    facts: list[ScrapedPriceFact] = []
    rows = table.find_all("tr")

    for row_index, row in enumerate(rows):
        cells = row.find_all("td")
        if len(cells) < 5:
            continue
        sno_raw = cells[0].get_text(strip=True)
        if not sno_raw.isdigit():
            continue  # title or header row rendered as <td>

        event_date = _parse_row_date(cells[1].get_text(strip=True))
        if event_date is None:
            _emit_skip_warning(
                reason="unparseable auction date",
                raw=cells[1].get_text(strip=True),
                row_index=row_index,
                source_url=source_url,
            )
            continue

        market_raw = cells[2].get_text(strip=True)
        if not market_raw:
            _emit_skip_warning(
                reason="empty market name",
                raw="",
                row_index=row_index,
                source_url=source_url,
            )
            continue
        market_slug = _classify_market(market_raw)
        market_note: str | None = None
        if market_slug not in _KNOWN_MARKETS:
            market_note = f"non-canonical market slug (raw={market_raw!r})"

        grade, grade_note = _classify_grade(cells[3].get_text(strip=True))

        price = _parse_price(cells[4].get_text(strip=True))
        if price is None:
            _emit_skip_warning(
                reason="non-numeric or empty price cell",
                raw=cells[4].get_text(strip=True),
                row_index=row_index,
                market=market_slug,
                grade=grade,
                source_url=source_url,
            )
            continue

        note_parts = [f"parsed from auction archive row {row_index}"]
        if grade_note:
            note_parts.append(grade_note)
        if market_note:
            note_parts.append(market_note)

        facts.append(
            ScrapedPriceFact(
                commodity=COMMODITY_SLUG,
                grade=grade,
                form=None,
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

    return facts


def _find_large_cardamom_table(soup: BeautifulSoup) -> Tag | None:
    """Locate the Large Cardamom table.

    Strategy: look for a table whose caption / preceding heading / cell text
    mentions "Large Cardamom". Falls back to the first table containing both
    "Bada Dana" and "Chota Dana" in its header row.
    """
    for table in soup.find_all("table"):
        # Check caption
        caption = table.find("caption")
        if caption and any(
            k in caption.get_text(strip=True).lower() for k in _LARGE_CARDAMOM_KEYWORDS
        ):
            return table

        # Check id / class
        table_id = (table.get("id") or "").lower()
        if "large" in table_id and "cardamom" in table_id:
            return table

    # Fallback: any table whose header row contains both grade names.
    for table in soup.find_all("table"):
        header_texts = [
            th.get_text(strip=True).lower() for th in table.find_all("th")
        ]
        header_blob = " ".join(header_texts)
        has_bada = any(k in header_blob for k in _BADADANA_KEYWORDS if k != "large")
        has_chota = any(k in header_blob for k in _CHOTADANA_KEYWORDS if k != "small")
        if has_bada and has_chota:
            return table

    return None


def parse_spices_board_html(
    html: str,
    source_url: str,
    fetch_dt: datetime | None = None,
) -> list[ScrapedPriceFact]:
    """Parse Spices Board daily-price HTML into :class:`ScrapedPriceFact` list.

    Parameters
    ----------
    html:
        Raw HTML body.
    source_url:
        The URL the HTML was fetched from (populated onto every emitted fact).
    fetch_dt:
        UTC timestamp when the HTML was fetched. Used for
        ``fetch_datetime`` on every fact and as a fallback for
        ``event_date`` when the page doesn't advertise a report date.
        If ``None``, the current UTC time is used (avoid this in production).

    Returns
    -------
    list[ScrapedPriceFact]
        One fact per (market, grade) cell that parsed successfully. Skipped
        cells emit a WARNING-level log record with the raw cell text and row
        index; they never appear in the output.

    Raises
    ------
    IngestionError
        Only for structural failures — specifically, the Large Cardamom
        table cannot be located at all. Partial parse (some cells empty) is
        NOT an error.
    """
    if fetch_dt is None:
        fetch_dt = datetime.now(tz=UTC)
    elif fetch_dt.tzinfo is None:
        # Enforce timezone-awareness on the DTO field.
        fetch_dt = fetch_dt.replace(tzinfo=UTC)

    soup = BeautifulSoup(html, "lxml")

    # Post-2026 site layout: long-format Auction Price Archive on
    # daily-price-large.html.  Try it first; fall back to the legacy
    # wide-format (Market | Bada Dana | Chota Dana) table.
    archive_table = _find_auction_archive_table(soup)
    if archive_table is not None:
        facts = _parse_auction_archive_rows(archive_table, source_url, fetch_dt)
        _log.info(
            "spices_board.parse_complete",
            source_url=source_url,
            facts_emitted=len(facts),
            layout="auction_archive",
        )
        return facts

    table = _find_large_cardamom_table(soup)
    if table is None:
        raise IngestionError(
            "Large Cardamom price table not found in Spices Board HTML",
            context={
                "source_url": source_url,
                "html_length": len(html),
                "tables_found": len(soup.find_all("table")),
            },
        )

    # Determine column mapping from the header row.
    header_cells = table.find_all("th")
    if not header_cells:
        # Some layouts stuff headers in the first <tr> as <td>.
        first_row = table.find("tr")
        header_cells = first_row.find_all(["th", "td"]) if first_row else []

    if not header_cells:
        raise IngestionError(
            "Large Cardamom table has no header row",
            context={"source_url": source_url},
        )

    # Column index → (grade_slug, note). None means 'not a price column' (e.g. market name).
    column_grades: dict[int, tuple[str, str | None]] = {}
    for idx, cell in enumerate(header_cells):
        raw = cell.get_text(strip=True)
        lowered = raw.lower()
        if any(
            marker in lowered
            for marker in ("centre", "center", "market", "auction", "location")
        ):
            continue  # first (market-name) column
        if idx == 0:
            # First column with no keyword hit — assume it's the market column.
            continue
        grade, note = _classify_grade(raw)
        column_grades[idx] = (grade, note)

    if not column_grades:
        raise IngestionError(
            "No recognisable price columns in Large Cardamom table header",
            context={
                "source_url": source_url,
                "header_texts": [c.get_text(strip=True) for c in header_cells],
            },
        )

    # Determine event date from page, or fall back.
    page_date, date_note = _extract_page_date(soup)
    if page_date is None:
        page_date = fetch_dt.date()

    # Iterate body rows.
    body = table.find("tbody") or table
    data_rows = [
        r
        for r in body.find_all("tr")
        if r.find_all("td")  # skip header rows that live inside tbody
    ]

    facts: list[ScrapedPriceFact] = []

    for row_index, row in enumerate(data_rows):
        cells = row.find_all("td")
        if not cells:
            continue

        market_raw = cells[0].get_text(strip=True)
        if not market_raw:
            _emit_skip_warning(
                reason="empty market name",
                raw="",
                row_index=row_index,
                source_url=source_url,
            )
            continue
        market_slug = _classify_market(market_raw)
        market_note: str | None = None
        if market_slug not in _KNOWN_MARKETS:
            market_note = f"non-canonical market slug (raw={market_raw!r})"

        for col_idx, (grade, grade_note) in column_grades.items():
            if col_idx >= len(cells):
                _emit_skip_warning(
                    reason="row shorter than header",
                    raw=f"cells={len(cells)} col_idx={col_idx}",
                    row_index=row_index,
                    source_url=source_url,
                )
                continue
            raw_price = cells[col_idx].get_text(strip=True)
            price = _parse_price(raw_price)
            if price is None:
                _emit_skip_warning(
                    reason="non-numeric or empty price cell",
                    raw=raw_price,
                    row_index=row_index,
                    market=market_slug,
                    grade=grade,
                    source_url=source_url,
                )
                continue

            note_parts = [f"parsed from HTML table row {row_index}"]
            if grade_note:
                note_parts.append(grade_note)
            if market_note:
                note_parts.append(market_note)
            if date_note:
                note_parts.append(date_note)
            extraction_note = "; ".join(note_parts)

            facts.append(
                ScrapedPriceFact(
                    commodity=COMMODITY_SLUG,
                    grade=grade,
                    form=None,
                    value_numeric=price,
                    unit=PRICE_UNIT,
                    location=market_slug,
                    event_date=page_date,
                    fetch_datetime=fetch_dt,
                    source_url=source_url,
                    source_tier=SOURCE_TIER,
                    confidence="high",
                    extraction_note=extraction_note,
                )
            )

    _log.info(
        "spices_board.parse_complete",
        source_url=source_url,
        facts_emitted=len(facts),
        rows_scanned=len(data_rows),
    )
    return facts


def _emit_skip_warning(*, reason: str, raw: str, row_index: int, **extra: object) -> None:
    """Emit a WARNING for a skipped cell — via structlog AND stdlib logging.

    Dual emission is intentional: structlog uses ``PrintLoggerFactory`` in
    :mod:`shared.logging` (which writes to stdout, unrouted from stdlib), so
    pytest's :fixture:`caplog` won't see structlog records. Emitting a
    parallel stdlib WARNING lets tests verify skip behaviour while
    production still gets the rich structured event.
    """
    _log.warning(
        "spices_board.skip_cell",
        reason=reason,
        raw=raw,
        row_index=row_index,
        **extra,
    )
    _stdlog.warning(
        "spices_board.skip_cell reason=%s row_index=%d raw=%r extra=%s",
        reason,
        row_index,
        raw,
        extra,
    )


__all__ = [
    "RATE_LIMIT_KEY",
    "SOURCE_TIER",
    "COMMODITY_SLUG",
    "PRICE_UNIT",
    "fetch_spices_board",
    "parse_spices_board_html",
]
