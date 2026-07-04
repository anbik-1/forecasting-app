"""Public API for the ``forecast`` package (MVP-Zero, model version ``rules-v0.1``).

Exports:

* :func:`forecast_price` — main entry point (Layer A + Layer C orchestrator).
* :class:`ForecastResult` — immutable Pydantic output model.
* :data:`LAYER_A_VERSION` / :data:`LAYER_C_VERSION` — version tags.
"""

from __future__ import annotations

from forecast.baseline import LAYER_C_VERSION
from forecast.engine import MODEL_VERSION, forecast_price
from forecast.rules import LAYER_A_VERSION
from forecast.schemas import ForecastResult

__all__ = [
    "LAYER_A_VERSION",
    "LAYER_C_VERSION",
    "MODEL_VERSION",
    "ForecastResult",
    "forecast_price",
]
