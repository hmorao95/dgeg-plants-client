"""The layers served, and the building of ArcGIS ``where`` clauses.

The Direção-Geral de Energia e Geologia (DGEG) publishes its registries of
energy installations as layers of an ArcGIS map server
(``https://servergeo.dgeg.gov.pt/arcgis/rest/services/Visualizadores``),
one service per kind:

- ``wind``, ``solar``, ``hydro``, ``thermal`` and ``cogeneration``: power
  plants licensed by DGEG (services ``CE``, ``CS``, ``CH``, ``CT``,
  ``CC``), one row per turbine or block;
- ``self_consumption``: collective self-consumption schemes (``ACC``);
- ``biogas``: biogas consumers (``Biogas``);
- ``cng_stations``: natural-gas vehicle filling stations (``PEGNV``).
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import starmap
from typing import Any, Literal, cast

import pandas as pd
from wrapkit.log import package_logger

__all__ = [
    "LAYERS",
    "Layer",
    "LayerName",
    "layer_of",
    "sql_text",
    "where_clause",
]

_log = package_logger("dgeg_plants")

#: The layers' short names.
type LayerName = Literal[
    "wind",
    "solar",
    "hydro",
    "thermal",
    "cogeneration",
    "self_consumption",
    "biogas",
    "cng_stations",
]


@dataclass(frozen=True)
class Layer:
    """One layer: where it is and which date its bounds select on.

    Attributes:
        name: The short name (``wind``, ``solar``...).
        title: The layer's name on the server, in Portuguese.
        path: The layer's path below the services root.
        date_field: The date ``start`` and ``end`` select on (the operating
            licence's date), or ``None`` for a layer without dates.
    """

    name: LayerName
    title: str
    path: str
    date_field: str | None


#: The layers, by short name.
LAYERS: dict[LayerName, Layer] = {
    "wind": Layer("wind", "Centrais Eólicas", "CE/MapServer/0", "data_exploracao"),
    "solar": Layer("solar", "Centrais Solares", "CS/MapServer/0", "data_exploracao"),
    "hydro": Layer("hydro", "Centrais Hídricas", "CH/MapServer/0", "data_exploracao"),
    "thermal": Layer(
        "thermal", "Centrais Térmicas", "CT/MapServer/0", "data_exploracao"
    ),
    "cogeneration": Layer(
        "cogeneration", "Centrais Cogeração", "CC/MapServer/0", "data_exploracao"
    ),
    "self_consumption": Layer(
        "self_consumption", "Autoconsumo Coletivo", "ACC/MapServer/0", None
    ),
    "biogas": Layer("biogas", "Consumidores Biogás", "Biogas/MapServer/0", None),
    "cng_stations": Layer(
        "cng_stations", "Posto enchimento GNV", "PEGNV/MapServer/0", None
    ),
}


def layer_of(value: str) -> Layer:
    """Check a ``layer`` argument.

    Args:
        value: A short name of :data:`LAYERS` (case ignored).

    Returns:
        The layer.

    Raises:
        ValueError: For any other value.
    """
    key = str(value).strip().lower()
    for name, layer in LAYERS.items():
        if key == name:
            return layer
    msg = f"layer must be one of {', '.join(LAYERS)}; got {value!r}."
    raise ValueError(msg)


def _missing(value: object) -> bool:
    """Tell whether a value is missing.

    Args:
        value: Any value.

    Returns:
        ``True`` for ``None``, NaN and pandas' ``NA`` and ``NaT``.
    """
    return pd.api.types.is_scalar(value) and bool(pd.isna(value))


def _plain(value: object) -> object:
    """Turn a NumPy number, truth value or date into Python's own.

    Args:
        value: Any value.

    Returns:
        ``4`` for ``np.int64(4)``, a ``Timestamp`` for a ``np.datetime64``;
        any other value unchanged.
    """
    scalar = cast("Any", value)
    # NumPy's single values are arrays without a dimension; a column has one.
    if getattr(scalar, "ndim", None) != 0:
        return value
    if scalar.dtype.kind == "M":
        # Its item() is a bare number of nanoseconds, or a date, by its unit.
        return pd.Timestamp(scalar)
    return scalar.item() if scalar.dtype.kind in "biuf" else value


def sql_text(value: object) -> str:
    """Write a value as an SQL literal for a ``where`` clause.

    Args:
        value: Text (quoted, inner quotes doubled), a number (``4.0`` is
            written ``4``), a ``bool`` (as 1 or 0), a ``datetime`` (as
            ``TIMESTAMP 'YYYY-MM-DD HH:MM:SS'``) or a ``date`` (as ``DATE
            'YYYY-MM-DD'``), of Python, NumPy or pandas.

    Returns:
        The literal.

    Raises:
        ValueError: For a missing or infinite value, or another type.
    """
    plain = _plain(value)
    if isinstance(plain, bool):
        return "1" if plain else "0"
    if isinstance(plain, int):
        return repr(plain)
    if isinstance(plain, float) and math.isfinite(plain):
        # A column of whole numbers with a missing one among them holds decimals.
        return repr(int(plain) if plain.is_integer() else plain)
    # NaT counts as a datetime.
    if isinstance(plain, dt.datetime) and not _missing(plain):
        return f"TIMESTAMP '{plain:%Y-%m-%d %H:%M:%S}'"
    if isinstance(plain, dt.date) and not _missing(plain):
        return f"DATE '{plain.isoformat()}'"
    if isinstance(plain, str):
        return "'" + plain.replace("'", "''") + "'"
    msg = f"Cannot use {value!r} in a filter: give text, a number or a date."
    raise ValueError(msg)


def _listed(value: object) -> list[object] | None:
    """Read a filter's value as a list, if it is one.

    Args:
        value: One value or several.

    Returns:
        The values; ``None`` for a single value, and for a dict or a table,
        whose keys or column names would be taken for values.
    """
    if isinstance(value, Mapping) or getattr(value, "ndim", 1) != 1:
        return None
    if not pd.api.types.is_list_like(value):
        return None
    return list(cast("Any", value))


def _condition(field: str, value: object) -> str:
    """Write one filter as a condition.

    Args:
        field: The field name.
        value: One value, or a list, tuple, set, column (``Series``), array
            or other iterable of values. Missing values in it are left out,
            with a warning.

    Returns:
        ``field = v`` or ``field IN (v1, v2)``.

    Raises:
        ValueError: For a field name that is not a plain name, or a list
            that holds no value.
    """
    if not field.isidentifier():
        msg = f"Filter keys must be field names, got {field!r}."
        raise ValueError(msg)
    given = _listed(value)
    if given is None:
        return f"{field} = {sql_text(value)}"
    values = [v for v in given if not _missing(v)]
    if not values:
        msg = f"Give at least one value for {field}."
        raise ValueError(msg)
    if len(values) < len(given):
        _log.warning(
            "%d missing values of %s left out of the filter; records without a "
            "value are selected with where='%s IS NULL'",
            len(given) - len(values),
            field,
            field,
        )
    # Each value once: a plant's number stands on each of its blocks.
    literals = list(dict.fromkeys(sql_text(v) for v in values))
    if len(literals) > 1:
        return f"{field} IN ({', '.join(literals)})"
    return f"{field} = {literals[0]}"


def _noon(day: dt.date) -> dt.datetime:
    """Return noon (UTC) of a day: the edge between stored days.

    DGEG stores a day as its Lisbon midnight in UTC: 23:00 the day before in
    summer, 00:00 in winter. Every stored day therefore lies between noon
    of the day before and noon of the day itself.

    Args:
        day: The day.

    Returns:
        Noon of that day.
    """
    return dt.datetime(day.year, day.month, day.day, 12, tzinfo=dt.UTC)


def where_clause(
    filters: dict[str, object] | None = None,
    *,
    date_field: str | None = None,
    start: dt.date | None = None,
    end: dt.date | None = None,
    where: str | None = None,
) -> str:
    """Build the ``where`` clause of a query.

    Args:
        filters: Field to a value or a list of values (``{"distrito":
            ["Viseu", "Guarda"]}``), which may be a column or an array; text
            is compared as written, case included.
        date_field: The field ``start`` and ``end`` apply to.
        start: The first day kept.
        end: The last day kept.
        where: Any further condition, in ArcGIS SQL, added with ``AND``.

    Returns:
        The clause, ``1=1`` when nothing is selected.

    Raises:
        ValueError: If bounds are given for a layer without dates.
    """
    parts = list(starmap(_condition, (filters or {}).items()))
    if (start is not None or end is not None) and date_field is None:
        msg = "This layer has no licence dates: start and end do not apply."
        raise ValueError(msg)
    if start is not None:
        parts.append(f"{date_field} >= {sql_text(_noon(start - dt.timedelta(days=1)))}")
    if end is not None:
        parts.append(f"{date_field} < {sql_text(_noon(end))}")
    if where and where.strip():
        parts.append(f"({where.strip()})")
    return " AND ".join(parts) if parts else "1=1"
