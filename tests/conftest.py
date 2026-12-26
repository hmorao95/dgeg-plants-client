"""Shared pytest fixtures for the dgeg_plants test-suite.

The map server is never called. Its answers are built here, in the shape
ArcGIS sends them, from made-up data: layer descriptions with a few of the
real field names, and records with invented plants, owners, places and
numbers that follow simple formulas.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlsplit

import pytest
import responses
from wrapkit.testing import cli_logger_fixture

from dgeg_plants import DgegPlantsClient
from dgeg_plants.cli import _CLI_HANDLER_FLAG

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

# wrapkit's fixtures: fake sleeps, fresh throttles, an isolated home folder.
pytest_plugins = ["wrapkit.testing"]

# The services root every mocked route is registered under.
BASE = "https://servergeo.dgeg.gov.pt/arcgis/rest/services/Visualizadores"
WIND = f"{BASE}/CE/MapServer/0"
SOLAR = f"{BASE}/CS/MapServer/0"
CNG = f"{BASE}/PEGNV/MapServer/0"

# 2024-01-01T00:00:00Z in milliseconds since 1970 (Lisbon midnight in winter).
JAN_2024 = 1_704_067_200_000
DAY = 86_400_000
HOUR = 3_600_000


def wind_fields() -> list[dict[str, Any]]:
    """Return made-up wind field definitions (a subset of the real names)."""
    return [
        {"name": "objectid", "type": "esriFieldTypeOID", "alias": "OBJECTID"},
        {"name": "processo", "type": "esriFieldTypeInteger", "alias": "Processo"},
        {"name": "nome", "type": "esriFieldTypeString", "alias": "Nome"},
        {"name": "subparque", "type": "esriFieldTypeString", "alias": "Subparque"},
        {
            "name": "proprietario",
            "type": "esriFieldTypeString",
            "alias": "Proprietário",
        },
        {
            "name": "data_exploracao",
            "type": "esriFieldTypeDate",
            "alias": "Data Licença Exploração",
        },
        {
            "name": "potencia_instaladakva",
            "type": "esriFieldTypeDouble",
            "alias": "Potência Instalada (kVA)",
        },
        {"name": "distrito", "type": "esriFieldTypeString", "alias": "Distrito"},
        {"name": "shape", "type": "esriFieldTypeGeometry", "alias": "Shape"},
    ]


def wind_record(n: int) -> dict[str, Any]:
    """Return made-up wind record number ``n`` (1, 2, 3...).

    Odd records are stored at Lisbon midnight in winter (00:00 UTC), even
    ones at Lisbon midnight in summer (23:00 UTC the day before).
    """
    offset = 0 if n % 2 else -HOUR
    return {
        "objectid": n,
        "processo": 100 + n,
        "nome": f" Parque Inventado {n} ",
        "subparque": "" if n % 3 else f"Sub {n}",
        "proprietario": "Energia Inventada, S.A.",
        "data_exploracao": JAN_2024 + n * DAY + offset,
        "potencia_instaladakva": 1000.0 * n,
        "distrito": "Distrito Inventado" if n % 2 else "Outro Distrito",
    }


def square(n: int) -> dict[str, Any]:
    """Return a made-up block outline around (40 + n/10, -8 - n/10)."""
    x, y = -8 - n / 10, 40 + n / 10
    ring = [[x - 0.01, y - 0.02], [x + 0.01, y - 0.02], [x + 0.01, y + 0.02]]
    return {"rings": [[*ring, [x - 0.01, y + 0.02], ring[0]]]}


def query_answer(
    records: list[dict[str, Any]],
    fields: list[dict[str, Any]] | None = None,
    *,
    geometries: list[dict[str, Any]] | None = None,
    exceeded: bool = False,
) -> dict[str, Any]:
    """Wrap records as ArcGIS's query answer."""
    features: list[dict[str, Any]] = [{"attributes": r} for r in records]
    for feature, geometry in zip(features, geometries or [], strict=False):
        feature["geometry"] = geometry
    answer: dict[str, Any] = {
        "displayFieldName": "nome",
        "fields": [
            f for f in fields or wind_fields() if f["type"] != "esriFieldTypeGeometry"
        ],
        "features": features,
    }
    if exceeded:
        answer["exceededTransferLimit"] = True
    return answer


def grouped_answer(
    fields: list[dict[str, Any]], *groups: tuple[Any, ...]
) -> dict[str, Any]:
    """Return the answer to a grouped count: per group, its values and its count."""
    names = [*(str(f["name"]) for f in fields), "records"]
    return {
        "displayFieldName": "",
        "fields": [*fields, {"name": "records", "type": "esriFieldTypeBigInteger"}],
        "features": [{"attributes": dict(zip(names, g, strict=True))} for g in groups],
    }


def add(
    url: str, body: Any, *, status: int = 200, content_type: str = "application/json"
) -> None:
    """Register an answer for a URL (any query)."""
    text = body if isinstance(body, str) else json.dumps(body)
    responses.add(
        responses.GET,
        url,
        body=text.encode("utf-8"),
        status=status,
        content_type=content_type,
    )


def add_layer(url: str = WIND, fields: list[dict[str, Any]] | None = None) -> None:
    """Register a layer description."""
    add(
        url,
        {
            "name": "Made-up layer",
            "maxRecordCount": 2000,
            "fields": wind_fields() if fields is None else fields,
        },
    )


def add_query(body: Any, url: str = WIND, **options: Any) -> None:
    """Register one answer of a layer's ``query`` endpoint."""
    add(f"{url}/query", body, **options)


def sent(path: str = "query") -> list[dict[str, str]]:
    """Return the query parameters of each request whose path ends with ``path``."""
    found = []
    for call in responses.calls:
        parts = urlsplit(str(call.request.url))
        if parts.path.endswith(f"/{path}"):
            found.append(dict(parse_qsl(parts.query, keep_blank_values=True)))
    return found


@pytest.fixture
def client() -> Iterator[DgegPlantsClient]:
    """Return a client without an on-disk cache."""
    with DgegPlantsClient(cache_dir=None) as instance:
        yield instance


@pytest.fixture(autouse=True)
def _home(isolated_home: Path) -> None:
    """Point the home directory at a temporary folder.

    ``DEFAULT_CACHE_DIR`` means ``~/.cache/dgeg_plants``; a test that opts in
    to it must not touch the real home directory.
    """


# Undo any CLI logging setup a test made, so tests stay independent.
_reset_package_logger = cli_logger_fixture("dgeg_plants", _CLI_HANDLER_FLAG)


@pytest.fixture(autouse=True)
def sleeps(wrapkit_fresh_throttles: None, wrapkit_sleeps: list[float]) -> list[float]:
    """Record wrapkit's throttle and retry sleeps instead of sleeping.

    Returns:
        The seconds each sleep asked for, in order.
    """
    return wrapkit_sleeps
