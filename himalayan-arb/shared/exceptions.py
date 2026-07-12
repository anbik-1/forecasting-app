"""Exception hierarchy for himalayan-arb.

All application-specific errors inherit from :class:`HimalayanArbError`.  Each
exception accepts an optional ``context`` dict that carries structured data for
downstream logging/observability (e.g. correlation id, source URL, sanitized
payloads).  Never put secrets in ``context``.

Layers:
    HimalayanArbError            (base)
    ├── ConfigurationError       (missing/invalid config, unresolvable AWS)
    ├── IngestionError           (fetch/parse failures — Unit 3/4 scrapers)
    ├── ExtractionError          (structured-data extraction failures — Unit 4)
    └── ForecastError            (forecast generation failures — Unit 5)
"""

from __future__ import annotations

from typing import Any


class HimalayanArbError(Exception):
    """Base exception for every himalayan-arb runtime failure.

    Parameters
    ----------
    message:
        Human-readable error description.
    context:
        Optional structured metadata (dict). Must NOT contain secrets.
    """

    def __init__(self, message: str, context: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.context: dict[str, Any] = context or {}

    def __str__(self) -> str:  # pragma: no cover - trivial
        if not self.context:
            return self.message
        return f"{self.message} | context={self.context}"


class ConfigurationError(HimalayanArbError):
    """Raised when required configuration is missing or invalid.

    Common causes:
        * AWS region cannot be resolved from env or boto3 session.
        * A required API key is referenced but not set.
        * A malformed DB URL is provided.
    """


class IngestionError(HimalayanArbError):
    """Raised when a data ingestion step (fetch, parse, validate) fails."""


class ExtractionError(HimalayanArbError):
    """Raised when structured-data extraction from unstructured input fails."""


class ForecastError(HimalayanArbError):
    """Raised when forecast generation fails (e.g. insufficient data, math error)."""


__all__ = [
    "HimalayanArbError",
    "ConfigurationError",
    "IngestionError",
    "ExtractionError",
    "ForecastError",
]
