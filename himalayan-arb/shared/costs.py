"""LLM cost accounting for himalayan-arb.

Central pricing table + a pure-function cost calculator that
:class:`RealAnthropicClient` (Unit 4) calls when it logs a row into
``llm_calls``.  Kept out of ``shared/config.py`` on purpose — pricing is
public catalogue data, not per-environment configuration.

If a caller passes an unknown model the calculator returns ``Decimal('0')``
and logs a warning; we do NOT raise, because a logging path should never
crash the caller.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

from shared.logging import get_logger

_log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Model pricing catalogue (USD per 1,000 tokens).
#
# NOTE: keep keys lowercased.  Prices are published catalogue values as of
# 2026-07 for the models we call today; add rows here rather than sprinkling
# constants across the codebase.
# ---------------------------------------------------------------------------


MODEL_PRICING: Final[dict[str, dict[str, Decimal]]] = {
    # Anthropic Claude Sonnet 4.6 (default MVP-Zero model).
    "claude-sonnet-4-6": {
        "prompt_per_1k": Decimal("0.003"),
        "completion_per_1k": Decimal("0.015"),
    },
    "claude-sonnet-4-6-latest": {
        "prompt_per_1k": Decimal("0.003"),
        "completion_per_1k": Decimal("0.015"),
    },
    "claude-3-5-sonnet": {
        "prompt_per_1k": Decimal("0.003"),
        "completion_per_1k": Decimal("0.015"),
    },
    # AWS Bedrock — Mistral Large 3 (non-Claude backend, RealBedrockClient).
    # Operator-confirmed 2026-07-18: $0.50 / 1M input, $1.50 / 1M output
    # → $0.0005 / 1k input, $0.0015 / 1k output.
    "mistral-large-3": {
        "prompt_per_1k": Decimal("0.0005"),
        "completion_per_1k": Decimal("0.0015"),
    },
    # Offline mock: zero cost, still registered so callers never miss it.
    "mock-claude-sonnet-4-6": {
        "prompt_per_1k": Decimal("0.000"),
        "completion_per_1k": Decimal("0.000"),
    },
}


_ZERO: Final[Decimal] = Decimal("0")
_THOUSAND: Final[Decimal] = Decimal("1000")


def compute_call_cost(
    prompt_tokens: int | None,
    completion_tokens: int | None,
    model: str,
) -> Decimal:
    """Return the USD cost of an LLM call given its token usage.

    Parameters
    ----------
    prompt_tokens:
        Prompt (input) token count; ``None`` and negative values are
        clamped to zero.
    completion_tokens:
        Completion (output) token count; ``None`` and negative values are
        clamped to zero.
    model:
        Model slug; must match a key in :data:`MODEL_PRICING`.  Unknown
        models log a warning and return ``Decimal('0')``.

    Returns
    -------
    Decimal
        Cost in USD (positive).  Callers persist this directly in
        ``llm_calls.cost_usd`` (which is a ``Numeric(12, 6)`` column).

    Examples
    --------
    >>> compute_call_cost(1000, 500, "claude-sonnet-4-6")
    Decimal('0.010500')
    """
    pt = max(int(prompt_tokens or 0), 0)
    ct = max(int(completion_tokens or 0), 0)

    pricing = MODEL_PRICING.get(model.lower())
    if pricing is None:
        _log.warning("costs.unknown_model", model=model)
        return _ZERO

    prompt_cost = (Decimal(pt) / _THOUSAND) * pricing["prompt_per_1k"]
    completion_cost = (Decimal(ct) / _THOUSAND) * pricing["completion_per_1k"]
    total = prompt_cost + completion_cost
    # Quantize to 6 decimal places to match the DB column precision.
    return total.quantize(Decimal("0.000001"))


__all__ = ["MODEL_PRICING", "compute_call_cost"]
