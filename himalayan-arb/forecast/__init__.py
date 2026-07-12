"""Public API for the ``forecast`` package.

Exports:

* :func:`forecast_price` — main entry point (Layer A + optional Layer B + Layer C).
* :class:`ForecastResult` — immutable Pydantic output model.
* :class:`LayerBReasoner` — U6 LLM reasoning agent (opt-in).
* :data:`LAYER_A_VERSION` / :data:`LAYER_C_VERSION` / :data:`MODEL_VERSION` /
  :data:`MODEL_VERSION_WITH_LAYER_B` — version tags.
"""

from __future__ import annotations

from forecast.baseline import LAYER_C_VERSION
from forecast.engine import (
    MODEL_VERSION,
    MODEL_VERSION_WITH_LAYER_B,
    forecast_price,
)
from forecast.layer_b import LayerBReasoner
from forecast.rules import LAYER_A_VERSION
from forecast.schemas import ForecastResult, LayerBOutput

__all__ = [
    "LAYER_A_VERSION",
    "LAYER_C_VERSION",
    "MODEL_VERSION",
    "MODEL_VERSION_WITH_LAYER_B",
    "ForecastResult",
    "LayerBOutput",
    "LayerBReasoner",
    "forecast_price",
]
