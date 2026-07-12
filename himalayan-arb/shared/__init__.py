"""Public entrypoints for the ``shared`` package.

Downstream packages (P2 models, P3 forecast, P4 ingestion, P5 dashboard) should
import from this module rather than reaching into internal files.
"""

from shared.config import Config
from shared.exceptions import ConfigurationError, HimalayanArbError
from shared.logging import get_logger

__all__ = [
    "Config",
    "get_logger",
    "HimalayanArbError",
    "ConfigurationError",
]
