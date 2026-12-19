"""A typed Python wrapper for DGEG's registries of power plants in Portugal.

The Direção-Geral de Energia e Geologia publishes its licensed wind, solar,
hydro, thermal and cogeneration plants, collective self-consumption
schemes, biogas consumers and natural-gas filling stations on an ArcGIS
map server.
"""

from __future__ import annotations

# Re-export the public surface so callers can do `from dgeg_plants import
# DgegPlantsClient` without reaching into the submodules.
from dgeg_plants.client import PAGE_SIZE, RATE_LIMIT, ROOT, DgegPlantsClient
from dgeg_plants.exceptions import (
    BlockedError,
    DgegPlantsError,
    DgegPlantsHTTPError,
    QueryError,
)
from dgeg_plants.layers import LAYERS, Layer, LayerName

# Keep in sync with [project.version] in pyproject.toml and CITATION.cff.
__version__ = "0.1.0"

# __all__ defines the supported API and what `from dgeg_plants import *` exposes.
__all__ = [
    "LAYERS",
    "PAGE_SIZE",
    "RATE_LIMIT",
    "ROOT",
    "BlockedError",
    "DgegPlantsClient",
    "DgegPlantsError",
    "DgegPlantsHTTPError",
    "Layer",
    "LayerName",
    "QueryError",
    "__version__",
]
