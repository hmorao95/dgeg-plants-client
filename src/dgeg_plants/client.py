"""The HTTP and data layer: :class:`DgegPlantsClient`.

The Direção-Geral de Energia e Geologia (DGEG) publishes its registries of
licensed power plants and other energy installations as layers of an
ArcGIS map server. This client asks the layers' ``query`` endpoint for
records, counts and grouped counts, and returns typed frames.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import re
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack, overload, override

import pandas as pd
from wrapkit.client import BaseClient
from wrapkit.frames import as_polars as to_polars
from wrapkit.frames import period_end, period_start
from wrapkit.http import RateLimit, RetryPolicy
from wrapkit.io import write_frame
from wrapkit.log import package_logger

from dgeg_plants.exceptions import (
    BlockedError,
    DgegPlantsError,
    DgegPlantsHTTPError,
    QueryError,
)
from dgeg_plants.layers import LAYERS, layer_of, where_clause

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence
    from pathlib import Path

    import polars as pl
    import requests
    from wrapkit.client import ClientOptions

    from dgeg_plants.layers import Layer, LayerName

__all__ = ["PAGE_SIZE", "RATE_LIMIT", "ROOT", "DgegPlantsClient"]

#: The map server's folder of services; each layer is below it.
ROOT = "https://servergeo.dgeg.gov.pt/arcgis/rest/services/Visualizadores"

#: The request limit the client keeps to. The server publishes none and
#: sends no rate-limit headers; one request a second is the client's choice.
RATE_LIMIT = RateLimit(
    requests_per_second=1.0,
    source="none published (no rate-limit headers); one a second chosen",
)

#: Records asked for per request: the smallest limit of the layers (2,000).
#: The largest layer (wind, about 2,900 rows) takes two requests.
PAGE_SIZE = 2_000

# Names the source in error messages.
_SOURCE = "DGEG's map server (servergeo.dgeg.gov.pt)"

# ArcGIS field types read as whole numbers, decimals and dates.
_INTEGERS = frozenset(
    {"esriFieldTypeOID", "esriFieldTypeInteger", "esriFieldTypeSmallInteger"}
)
_DECIMALS = frozenset({"esriFieldTypeDouble", "esriFieldTypeSingle"})
_DATES = frozenset({"esriFieldTypeDate", "esriFieldTypeDateOnly"})

# Fields of the layer that are not data: the map geometry.
_SKIPPED = frozenset({"esriFieldTypeGeometry"})

# The spatial reference of latitude and longitude (WGS 84).
_WGS84 = "4326"

# The most pages read in one call: far more than any layer needs.
_MAX_PAGES = 1_000


# A day in numbers with its year last. pandas takes the month first where it can:
# 01/11/2026, 1 November as days are written in Portugal, would be 11 January.
_YEAR_LAST = re.compile(r"(\d{1,2})[-/. ]+(\d{1,2})[-/. ]+\d")

# Text that pandas takes for one day though it is none: a quarter written first
# (3Q2024) or with a T for "trimestre" (2024-T2, read as February), an unfinished
# date (2024-) and two days (2024-06-15/2024-06-20).
_NOT_A_DAY = re.compile(
    r"\d?[QT]\d?\W?\d{4}|\d{4}\W?\d?T\d?$|\d{4}\W+$|"
    r"\d{4}\D\d{1,2}\D\d{1,2}(?![\dTZ]|$|\s+\d{1,2}:)",
    re.IGNORECASE,
)


def _days_of(value: object) -> tuple[dt.date, dt.date]:
    """Read the first and the last day of a day or a period.

    Args:
        value: A year or text (``2024``, ``2024-Q2``, ``2024-06``,
            ``2024-06-15``); a time of day is dropped.

    Returns:
        The two days, the same for a day.

    Raises:
        ValueError: If the text is not one day or period, or is a day that can
            be read in two ways (``01/11/2026``; ``30/11/2026`` cannot).
    """
    text = str(value).strip()
    parts = _YEAR_LAST.match(text)
    numbers = {int(n) for n in parts.groups()} if parts else {0}
    # Two different numbers up to 12 can each be the month.
    clear = len(numbers) == 1 or max(numbers) > 12  # ruff: ignore[magic-value-comparison] - months
    if clear and not _NOT_A_DAY.match(text):
        # period_end gives the day after a year, quarter or month, but a day as it
        # is. Only the days are compared: "today" gives two instants.
        first, after = period_start(text).date(), period_end(text).date()
        # A year that is not in the text is a guess (24-06-15, 12:30).
        if f"{first.year:04d}" in text or text.lower() in {"now", "today"}:
            return first, first if after == first else after - dt.timedelta(days=1)
    msg = (
        f"Cannot read {text!r} as one day or period in one way only: write a day "
        "year first, as 2024-06-15, and a quarter as 2024-Q2."
    )
    raise ValueError(msg)


def _start_day(value: dt.date | str | int | None) -> dt.date | None:
    """Read a ``start`` bound.

    Args:
        value: A ``date``, a year, text (``2024``, ``2024-Q2``,
            ``2024-06``, ``2024-06-15``) or ``None``.

    Returns:
        The first day kept, or ``None``.

    Raises:
        ValueError: If the text is not a period or day, or can be read in two
            ways.
    """  # ruff: ignore[extraneous-docstring-exception] - raised by _days_of
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return _days_of(value)[0]


def _end_day(value: dt.date | str | int | None) -> dt.date | None:
    """Read an ``end`` bound; a day is kept, and a period is kept whole.

    Args:
        value: A ``date``, a year, text (``2024-06`` ends on 30 June) or
            ``None``.

    Returns:
        The last day kept, or ``None``.

    Raises:
        ValueError: If the text is not a period or day, or can be read in two
            ways.
    """  # ruff: ignore[extraneous-docstring-exception] - raised by _days_of
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return _days_of(value)[1]


def _names(value: str | Sequence[str] | None) -> list[str] | None:
    """Turn one field name or a list of them into a list.

    Args:
        value: ``"distrito"``, ``"distrito,concelho"``, a list, or ``None``.

    Returns:
        The names, trimmed, or ``None``.
    """
    if value is None:
        return None
    items = value.split(",") if isinstance(value, str) else list(value)
    names = [str(v).strip() for v in items if str(v).strip()]
    return names or None


def _answer(resp: requests.Response, label: str) -> dict[str, Any]:
    """Read an answer of the map server.

    Args:
        resp: The answer.
        label: The request's name, for messages.

    Returns:
        The decoded JSON object.

    Raises:
        QueryError: If the server refused the query.
        DgegPlantsError: If the answer is not a JSON object.
    """
    try:
        data = json.loads(resp.content.decode("utf-8-sig"))
    except ValueError:
        msg = f"{_SOURCE} answered {label} with something other than JSON."
        raise DgegPlantsError(msg) from None
    if not isinstance(data, dict):
        msg = f"{_SOURCE} answered {label} with JSON of an unexpected shape."
        raise DgegPlantsError(msg)
    error = data.get("error")
    if isinstance(error, dict):
        details = [str(d) for d in error.get("details") or []]
        code = error.get("code")
        raise QueryError(
            code if isinstance(code, int) else None,
            str(error.get("message", "")),
            details,
        )
    return data


def _days(column: pd.Series) -> pd.Series:
    """Read stored dates as days.

    DGEG stores a day as its Lisbon midnight in UTC milliseconds (23:00 the
    day before in summer, 00:00 in winter). Adding twelve hours and keeping
    the day gives the day meant, whatever the offset.

    Args:
        column: Milliseconds since 1970 (UTC), or missing.

    Returns:
        The days, as datetimes at midnight without a time zone.
    """
    # Missing values stay out: pandas 2.2 fails on them in some runs.
    millis = pd.to_numeric(column, errors="coerce").dropna()
    stamps = pd.to_datetime(millis, unit="ms") + pd.Timedelta(hours=12)
    return stamps.dt.floor("D").astype("datetime64[ns]").reindex(column.index)


def _centre(geometry: object) -> tuple[float | None, float | None]:
    """Find the centre of a geometry's extent.

    Args:
        geometry: An ArcGIS point (``x``, ``y``) or polygon (``rings``), in
            degrees, or anything else.

    Returns:
        Latitude and longitude, or ``(None, None)``.
    """
    if not isinstance(geometry, dict):
        return None, None
    if "x" in geometry and "y" in geometry:
        x, y = geometry.get("x"), geometry.get("y")
        if isinstance(x, (int, float)) and isinstance(y, (int, float)):
            return float(y), float(x)
        return None, None
    points = [
        point
        for ring in geometry.get("rings") or geometry.get("paths") or []
        for point in ring
        if isinstance(point, list) and len(point) >= 2  # ruff: ignore[magic-value-comparison] - x and y
    ]
    if not points:
        return None, None
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    return (min(ys) + max(ys)) / 2, (min(xs) + max(xs)) / 2


def _typed(
    rows: list[dict[str, Any]], fields: Sequence[dict[str, Any]]
) -> pd.DataFrame:
    """Type the records of a query by the layer's field definitions.

    Args:
        rows: The records' ``attributes``.
        fields: The field definitions of the answer (name and type).

    Returns:
        One row per record, the fields in the server's order: whole numbers
        as ``Int64``, decimals as ``float64``, dates as days, text trimmed
        (empty text missing).
    """
    kept = [f for f in fields if f.get("type") not in _SKIPPED]
    names = [str(f["name"]) for f in kept]
    frame = pd.DataFrame.from_records(rows, columns=names)
    for spec in kept:
        name, kind = str(spec["name"]), spec.get("type")
        column = frame[name]
        if kind in _INTEGERS:
            frame[name] = pd.to_numeric(column, errors="coerce").astype("Int64")
        elif kind in _DECIMALS:
            frame[name] = pd.to_numeric(column, errors="coerce").astype("float64")
        elif kind in _DATES:
            frame[name] = _days(column)
        else:
            text = column.map(lambda v: v.strip() if isinstance(v, str) else v)
            frame[name] = text.map(lambda v: v or None).astype(object)
    return frame


def _grouped(
    rows: list[dict[str, Any]], fields: Sequence[dict[str, Any]], groups: list[str]
) -> pd.DataFrame:
    """Type the answer to a grouped count.

    Args:
        rows: The groups' ``attributes``: the group fields and ``records``.
        fields: The field definitions of the answer (name and type).
        groups: The group fields as asked for, in any case.

    Returns:
        One row per group, sorted; see :meth:`DgegPlantsClient.counts`.

    Raises:
        DgegPlantsError: If the answer lacks a field asked for.
    """
    names = rows[0] if rows else [*groups, "records"]
    frame = _typed(rows, fields or [{"name": name} for name in names])
    # The server answers with its own spelling (lower case) of a field.
    own = {str(name).lower(): str(name) for name in frame.columns}
    absent = [g for g in groups if g.lower() not in own]
    if absent:
        msg = f"{_SOURCE} sent counts without the field {', '.join(absent)}."
        raise DgegPlantsError(msg)
    by = list(dict.fromkeys(own[g.lower()] for g in groups))
    for name in by:
        if frame[name].dtype == object:
            # Missing group values become None, not NaN, in text columns.
            frame[name] = frame[name].where(frame[name].notna(), None)
    counts = pd.to_numeric(frame["records"], errors="coerce").astype("Int64")
    # Groups can be equal once their text is trimmed: add them up.
    keys = [frame[name] for name in by]
    frame["records"] = counts.groupby(keys, dropna=False).transform("sum")
    return (
        frame[[*by, "records"]]
        .drop_duplicates(by)
        .sort_values(by, kind="stable", ignore_index=True, na_position="last")
    )


def _bounds(
    start: dt.date | str | int | None, end: dt.date | str | int | None
) -> tuple[dt.date | None, dt.date | None]:
    """Read ``start`` and ``end``.

    Args:
        start: See :meth:`DgegPlantsClient.records`.
        end: See :meth:`DgegPlantsClient.records`.

    Returns:
        The first and last days kept.

    Raises:
        ValueError: If ``start`` is after ``end``.
    """
    first, last = _start_day(start), _end_day(end)
    if first is not None and last is not None and first > last:
        msg = f"start ({first}) is after end ({last})."
        raise ValueError(msg)
    return first, last


class DgegPlantsClient(BaseClient):
    """Client for DGEG's registries of power plants and energy installations.

    Eight layers are served (``layer``): ``wind``, ``solar``, ``hydro``,
    ``thermal`` and ``cogeneration`` power plants, ``self_consumption``
    schemes, ``biogas`` consumers and ``cng_stations``. See them with
    :meth:`layers` and their fields with :meth:`fields`.

    The client keeps to :data:`RATE_LIMIT`, one request a second. Answers
    can be cached on disk (off by default) for six hours; errors are not.

    Example:
        >>> from dgeg_plants import DgegPlantsClient
        >>> with DgegPlantsClient() as client:  # doctest: +SKIP
        ...     wind = client.records("wind", start="2020")
        ...     by_district = client.counts("solar", "distrito")
    """

    distribution: ClassVar[str] = "dgeg-plants-client"
    project_url: ClassVar[str] = "https://github.com/hmorao95/dgeg-plants-client"
    default_base_url: ClassVar[str] = ROOT
    default_timeout: ClassVar[float] = 120.0
    rate_limit = RATE_LIMIT
    retry_policy: ClassVar[RetryPolicy] = RetryPolicy(
        statuses=frozenset({429, 500, 502, 503, 504}),
        retry_after_statuses=frozenset({429, 503}),
    )
    logger = package_logger("dgeg_plants")
    error_class: ClassVar[type[Exception]] = DgegPlantsError
    default_cache_ttl: ClassVar[float] = 6 * 3600.0
    force_user_agent: ClassVar[bool] = True

    def __init__(self, **options: Unpack[ClientOptions]) -> None:
        """Set the client up; performs no network access.

        Args:
            **options: Keyword-only options of wrapkit's ``BaseClient``:
                ``timeout`` (seconds, default 120), ``session`` (a
                ``requests.Session`` to send through), ``requests_per_second``
                (at most 1), ``max_retries``, ``cache_dir`` (a folder, or
                wrapkit's ``DEFAULT_CACHE_DIR`` for ``~/.cache/dgeg_plants``;
                ``None``, the default, turns the cache off) and
                ``cache_ttl`` (seconds, default six hours).
        """
        super().__init__(**options)
        # Layer descriptions already read, by layer.
        self._layers: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------ #
    # HTTP
    # ------------------------------------------------------------------ #
    @override
    def _check(self, resp: requests.Response, label: str) -> None:
        """Map a web page, an error status or an error object to the package's errors.

        An answer refused here is not cached.

        Args:
            resp: The answer.
            label: The request's name, for messages.

        Raises:
            BlockedError: For an HTML answer.
            DgegPlantsHTTPError: For a status of 400 or more.
            QueryError: If the server refused the query (with HTTP 200).
            DgegPlantsError: If the answer is not a JSON object.
        """  # ruff: ignore[extraneous-docstring-exception] - the last two are raised by _answer
        if "html" in resp.headers.get("Content-Type", "").lower():
            msg = (
                f"{_SOURCE} answered {label} with a web page (HTTP "
                f"{resp.status_code}), not data: a block or an outage. Wait "
                "and retry later."
            )
            raise BlockedError(msg)
        if resp.status_code >= 400:  # ruff: ignore[magic-value-comparison] - the first error status
            # "<" is excluded inside a tag, so a run of them takes linear time.
            plain = re.sub(r"<[^<>]+>", " ", resp.text)
            text = " ".join(html.unescape(plain).split())
            raise DgegPlantsHTTPError(
                resp.status_code, resp.url.split("?", 1)[0], text[:200]
            )
        _answer(resp, label)

    def _get(self, path: str, params: dict[str, str], label: str) -> dict[str, Any]:
        """Send a GET through the throttle, the retries and the cache.

        Args:
            path: The path below :data:`ROOT`.
            params: The query parameters (``f=json`` is added).
            label: The request's name, for logs and messages.

        Returns:
            The decoded JSON object.

        Raises:
            QueryError: If the server refused the query.
            DgegPlantsError: If the answer is not a JSON object.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _answer
        query = {**params, "f": "json"}
        resp = self._send("GET", path, params=query, label=label, cache=True)
        try:
            return _answer(resp, label)
        except DgegPlantsError:
            # _check refuses such an answer as it arrives, so this one is an error
            # that an earlier version stored in the cache.
            self.logger.debug("Cached error for %s: asking again", label)
        resp = self._send("GET", path, params=query, label=label, cache=False)
        return _answer(resp, label)

    def _layer(self, layer: Layer) -> dict[str, Any]:
        """Read a layer's description once.

        Args:
            layer: The layer.

        Returns:
            The layer's JSON description (fields, domains, limits).
        """
        if layer.name not in self._layers:
            self._layers[layer.name] = self._get(
                layer.path, {}, f"the {layer.name} layer"
            )
        return self._layers[layer.name]

    def _id_field(self, layer: Layer) -> str:
        """Find a layer's object-id field, to page in its order.

        Args:
            layer: The layer.

        Returns:
            The field's name (``objectid`` on every layer seen).
        """
        for spec in self._layer(layer).get("fields") or []:
            if spec.get("type") == "esriFieldTypeOID":
                return str(spec.get("name"))
        return "objectid"

    # ------------------------------------------------------------------ #
    # Layers and fields
    # ------------------------------------------------------------------ #
    @staticmethod
    def layers() -> pd.DataFrame:
        """List the layers; sends no request.

        Returns:
            One row per layer: ``layer`` (the short name), ``title`` (the
            server's name), ``path`` (below :data:`ROOT`) and
            ``date_field`` (what ``start`` and ``end`` select on, if any).
        """
        rows = [
            {
                "layer": layer.name,
                "title": layer.title,
                "path": layer.path,
                "date_field": layer.date_field,
            }
            for layer in LAYERS.values()
        ]
        return pd.DataFrame(rows, columns=["layer", "title", "path", "date_field"])

    def fields(self, layer: LayerName | str) -> pd.DataFrame:
        """Describe a layer's fields (one request, then kept).

        Args:
            layer: A short name of :meth:`layers`.

        Returns:
            One row per field: ``field`` (the name to filter and group on),
            ``type`` (ArcGIS's, without the ``esriFieldType`` prefix) and
            ``label`` (the Portuguese label).
        """
        description = self._layer(layer_of(layer))
        rows = [
            {
                "field": spec.get("name"),
                "type": str(spec.get("type", "")).removeprefix("esriFieldType"),
                "label": spec.get("alias"),
            }
            for spec in description.get("fields") or []
            if spec.get("type") not in _SKIPPED
        ]
        return pd.DataFrame(rows, columns=["field", "type", "label"])

    # ------------------------------------------------------------------ #
    # Queries
    # ------------------------------------------------------------------ #
    def count(
        self,
        layer: LayerName | str,
        filters: dict[str, object] | None = None,
        *,
        start: dt.date | str | int | None = None,
        end: dt.date | str | int | None = None,
        where: str | None = None,
    ) -> int:
        """Count the records a query selects (one request).

        Args:
            layer: A short name of :meth:`layers`.
            filters: See :meth:`records`.
            start: See :meth:`records`.
            end: See :meth:`records`.
            where: See :meth:`records`.

        Returns:
            The number of records.

        Raises:
            DgegPlantsError: If the answer holds no count.
        """
        lay = layer_of(layer)
        first, last = _bounds(start, end)
        clause = where_clause(
            filters, date_field=lay.date_field, start=first, end=last, where=where
        )
        data = self._get(
            f"{lay.path}/query",
            {"where": clause, "returnCountOnly": "true"},
            f"count of {lay.name}",
        )
        count = data.get("count")
        if not isinstance(count, int):
            msg = f"{_SOURCE} sent no count: {str(data)[:200]}"
            raise DgegPlantsError(msg)
        return count

    @overload
    def records(
        self,
        layer: LayerName | str,
        filters: dict[str, object] | None = ...,
        *,
        start: dt.date | str | int | None = ...,
        end: dt.date | str | int | None = ...,
        where: str | None = ...,
        fields: str | Sequence[str] | None = ...,
        positions: bool = ...,
        as_polars: Literal[False] = ...,
    ) -> pd.DataFrame: ...

    @overload
    def records(
        self,
        layer: LayerName | str,
        filters: dict[str, object] | None = ...,
        *,
        start: dt.date | str | int | None = ...,
        end: dt.date | str | int | None = ...,
        where: str | None = ...,
        fields: str | Sequence[str] | None = ...,
        positions: bool = ...,
        as_polars: Literal[True],
    ) -> pl.DataFrame: ...

    def records(  # ruff: ignore[too-many-parameters] - keyword-only query options
        self,
        layer: LayerName | str,
        filters: dict[str, object] | None = None,
        *,
        start: dt.date | str | int | None = None,
        end: dt.date | str | int | None = None,
        where: str | None = None,
        fields: str | Sequence[str] | None = None,
        positions: bool = False,
        as_polars: bool = False,
    ) -> pd.DataFrame | pl.DataFrame:
        """Fetch a layer's records, as a typed frame.

        Records are asked for in pages of :data:`PAGE_SIZE`, in the order of
        the object id. Power-plant layers hold one row per turbine or block:
        see the README before adding up capacities.

        Args:
            layer: A short name of :meth:`layers`.
            filters: Field to a value or a list of values, compared on the
                server as written (case included): ``{"distrito": "Viseu"}``,
                ``{"subtipo_instalacao": ["Mini-hidrica", "Grande hidrica"]}``.
                The list may be a column of a frame or an array; missing
                values in it are left out, with a warning. Field names are
                those of :meth:`fields`.
            start: The first day kept (``2020``, ``2024-Q2``, ``2024-06``,
                ``2024-06-15`` or a ``date``; ``01/11/2026``, which can be
                read in two ways, is refused), on the operating licence's
                date (``data_exploracao``); records without one are left
                out. Power-plant layers only.
            end: The last day kept (``2024-06-15`` keeps 15 June, whatever
                its time); a period is kept whole.
            where: A further condition in ArcGIS SQL, added with ``AND``
                (``"potencia_ligacaokva >= 50000"``, ``"concelho LIKE
                '%Viseu%'"``).
            fields: The fields to return (all by default), as a list or a
                comma-separated text.
            positions: Also return ``latitude`` and ``longitude`` (WGS 84):
                the point, or the centre of a block's outline.
            as_polars: Return a polars frame (needs the ``polars`` extra).

        Returns:
            One row per record, the fields in the server's order: whole
            numbers as ``Int64``, decimals as ``float64``, dates as days,
            text trimmed.

        Raises:
            ValueError: For a bad argument (an unknown layer, a bound that
                cannot be read or can be read in two ways, ``start`` after
                ``end``, bounds on a layer without dates, a filter that is not
                a field name, an empty list of values or fields).
            DgegPlantsError: If a page brings no new record though more were
                due, or the server sends more pages than any layer holds.
        """  # ruff: ignore[extraneous-docstring-exception] - raised by layer_of, the where builder and _pages
        lay = layer_of(layer)
        chosen = ["*"] if fields is None else _names(fields)
        if not chosen:
            msg = "Give at least one field, or leave fields out for all of them."
            raise ValueError(msg)
        first, last = _bounds(start, end)
        clause = where_clause(
            filters, date_field=lay.date_field, start=first, end=last, where=where
        )
        order = self._id_field(lay)
        # The object id tells a page sent twice, so it is always asked for.
        added = not {"*", order.lower()} & {f.lower() for f in chosen}
        out_fields = ",".join([*chosen, order] if added else chosen)
        rows: list[dict[str, Any]] = []
        places: list[tuple[float | None, float | None]] = []
        definitions: list[dict[str, Any]] = []
        params = {
            "where": clause,
            "outFields": out_fields,
            "returnGeometry": "true" if positions else "false",
            "orderByFields": order,
            "resultRecordCount": str(PAGE_SIZE),
        }
        if positions:
            params["outSR"] = _WGS84
        for data in self._pages(lay, params):
            definitions = data.get("fields") or definitions
            features = data.get("features") or []
            rows.extend(f.get("attributes") or {} for f in features)
            places.extend(_centre(f.get("geometry")) for f in features)
        if not definitions and out_fields == "*":
            definitions = list(self._layer(lay).get("fields") or [])
        if added:
            definitions = [d for d in definitions if d.get("name") != order]
        frame = _typed(rows, definitions)
        if positions:
            frame["latitude"] = pd.Series([p[0] for p in places], dtype="float64")
            frame["longitude"] = pd.Series([p[1] for p in places], dtype="float64")
        return to_polars(frame, self.distribution) if as_polars else frame

    def _pages(self, layer: Layer, params: dict[str, str]) -> Iterator[dict[str, Any]]:
        """Read the records of a query page by page.

        Args:
            layer: The layer.
            params: The query; ``orderByFields`` is the object id, which is
                among the fields asked for.

        Yields:
            Each answer.

        Raises:
            DgegPlantsError: If a page brings no new record though more were
                due, or the server sends more pages than any layer holds.
        """
        seen: set[object] = set()
        read = 0
        more = False
        for _page in range(_MAX_PAGES):
            data = self._get(
                f"{layer.path}/query",
                {**params, "resultOffset": str(read)},
                f"{layer.name} records from {read}",
            )
            records = [f.get("attributes") or {} for f in data.get("features") or []]
            new = {r.get(params["orderByFields"]) for r in records} - seen
            # The server flags a page only if more records follow it.
            due, more = more, bool(data.get("exceededTransferLimit"))
            if not new and (records or due or more):
                msg = (
                    f"{_SOURCE} sent a page without a new record of {layer.name} "
                    f"after {read}; stopped, as records could be missing. Try again "
                    "later, and empty the cache folder first if you use one."
                )
                raise DgegPlantsError(msg)
            seen |= new
            read += len(records)
            yield data
            if len(records) < PAGE_SIZE and not more:
                return
        msg = f"{_SOURCE} kept sending pages after {_MAX_PAGES}; stopped."
        raise DgegPlantsError(msg)

    def counts(
        self,
        layer: LayerName | str,
        by: str | Sequence[str],
        filters: dict[str, object] | None = None,
        *,
        start: dt.date | str | int | None = None,
        end: dt.date | str | int | None = None,
        where: str | None = None,
    ) -> pd.DataFrame:
        """Count records by group, on the server (one request).

        Capacities are not added up here: on the power-plant layers a
        plant's capacity is repeated on each of its rows (see the README).

        Args:
            layer: A short name of :meth:`layers`.
            by: The field or fields to group by (``"distrito"``,
                ``["tipo_instalacao", "subtipo_instalacao"]``,
                ``"distrito,concelho"``), in upper or lower case.
            filters: See :meth:`records`.
            start: See :meth:`records`.
            end: See :meth:`records`.
            where: See :meth:`records`.

        Returns:
            One row per group, sorted by the group fields: the group fields,
            under the server's names and typed as in :meth:`records`, and
            ``records`` (``Int64``). Groups that differ only in outer spaces
            are one group.

        Raises:
            ValueError: If no field is given to group by.
            DgegPlantsError: If the answer lacks a field asked for, or the
                server marks it as cut at its limit.
        """
        groups = _names(by)
        if not groups:
            msg = "Give at least one field to group by."
            raise ValueError(msg)
        lay = layer_of(layer)
        first, last = _bounds(start, end)
        clause = where_clause(
            filters, date_field=lay.date_field, start=first, end=last, where=where
        )
        statistics = [
            {
                "statisticType": "count",
                "onStatisticField": self._id_field(lay),
                "outStatisticFieldName": "records",
            }
        ]
        data = self._get(
            f"{lay.path}/query",
            {
                "where": clause,
                "groupByFieldsForStatistics": ",".join(groups),
                "outStatistics": json.dumps(statistics),
                "orderByFields": ",".join(groups),
                "returnGeometry": "false",
            },
            f"{lay.name} counts by {','.join(groups)}",
        )
        if data.get("exceededTransferLimit"):
            msg = (
                f"{_SOURCE} sent only a part of the {lay.name} counts by "
                f"{','.join(groups)}: there are more groups than it sends at once. "
                "Group by fewer fields, or count the records in parts with filters."
            )
            raise DgegPlantsError(msg)
        rows = [f.get("attributes") or {} for f in data.get("features") or []]
        return _grouped(rows, data.get("fields") or [], groups)

    # ------------------------------------------------------------------ #
    # Files
    # ------------------------------------------------------------------ #
    def to_file(
        self,
        output: str | Path,
        layer: LayerName | str,
        filters: dict[str, object] | None = None,
        **options: Any,
    ) -> int:
        """Write records to a CSV, Excel, Parquet or JSON file.

        The format follows the extension (``.csv``, ``.xlsx``, ``.parquet``,
        ``.json``).

        Args:
            output: The file to write; its folder must exist.
            layer: A short name of :meth:`layers`.
            filters: See :meth:`records`.
            **options: Any other keyword option of :meth:`records` (not
                ``as_polars``).

        Returns:
            The number of records written.
        """
        frame = self.records(layer, filters, **options, as_polars=False)
        write_frame(frame, output)
        return len(frame)
