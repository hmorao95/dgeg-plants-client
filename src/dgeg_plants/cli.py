"""Command-line interface for the :mod:`dgeg_plants` package, powered by python-fire.

`Fire <https://github.com/google/python-fire>`_ turns the :class:`DgegPlantsCLI`
class into a CLI: each public method becomes a subcommand and its parameters
become flags. ``--log-level``, ``--log-file``, ``--requests-per-second``,
``--cache-dir`` and ``--no-cache`` are constructor flags shared by every
subcommand.

Filters are written ``field=a|b;other=c``: values of one field joined by
``|``, fields joined by ``;``.

Examples:
    What the layers hold::

        dgeg-plants layers
        dgeg-plants fields wind
        dgeg-plants count solar --start 2024

    Counts by group, computed on the server::

        dgeg-plants counts solar distrito
        dgeg-plants counts hydro "subtipo_instalacao,lic_exploracao"

    Records to stdout, or to a CSV / Excel / Parquet / JSON file::

        dgeg-plants records wind --filters "distrito=Viseu" --start 2020
        dgeg-plants to-file solar.parquet solar --positions
"""

from __future__ import annotations

import inspect
import io
import re
import sys
from typing import TYPE_CHECKING, Any

import requests
from wrapkit.cli import as_text, run, set_parse_fns
from wrapkit.http import QuotaExhausted
from wrapkit.log import configure_logging, package_logger

from dgeg_plants.client import DgegPlantsClient
from dgeg_plants.exceptions import DgegPlantsError

if TYPE_CHECKING:
    import pandas as pd
    from wrapkit.cache import CacheDir

# The package logger (the client logs to it); the CLI attaches its handlers here.
_log = package_logger("dgeg_plants")

# Marks the handlers the CLI installs, so reconfiguring replaces them instead of
# stacking duplicates.
_CLI_HANDLER_FLAG = "_dgeg_plants_cli_handler"

# Boolean flags, pinned to ``True`` so a bare flag works in any position
# (``dgeg-plants --no-cache fields wind``).
_BOOL_FLAGS = ("no_cache", "positions")

# The types (as ``fields`` names them) of the fields that hold numbers.
_NUMERIC = ("OID", "Integer", "SmallInteger", "Double", "Single")

# A number as typed in ``--filters``: ``4``, ``-4``, ``2.5``.
_NUMBER = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")

# What Fire takes for an option: ``--end``, ``-e``; not ``-4``.
_OPTION = re.compile(r"--|-[A-Za-z]")


def _filters(value: Any) -> dict[str, object] | None:
    """Read the ``--filters`` flag.

    Args:
        value: ``field=a|b;other=c`` text, a dict (Fire reads ``{...}`` as
            one), or ``None``.

    Returns:
        Field to a value or a list of values, or ``None``.

    Raises:
        ValueError: For a part without ``=``, or a field given twice.
    """
    if value is None:
        return None
    if isinstance(value, dict):
        return {str(k): v for k, v in value.items()}
    found: dict[str, object] = {}
    for part in str(value).split(";"):
        if not part.strip():
            continue
        field, sep, values = part.partition("=")
        if not sep or not field.strip():
            msg = f"--filters must look like field=a|b;other=c, got {part!r}."
            raise ValueError(msg)
        name = field.strip()
        # A field name in any case is the same field in SQL.
        if name.lower() in {k.lower() for k in found}:
            msg = (
                f"--filters gives {name} twice: write all its values together, as "
                f"{name}=a|b."
            )
            raise ValueError(msg)
        items = [v.strip() for v in values.split("|")]
        found[name] = items if len(items) > 1 else items[0]
    return found or None


def _numbers(value: object) -> object:
    """Read a filter's text as a number, where it is written as one.

    Args:
        value: A filter value, or a list of them.

    Returns:
        ``4`` for ``"4"`` and ``2.5`` for ``"2.5"``; any other value
        unchanged. A list is read item by item.
    """
    if isinstance(value, list):
        return [_numbers(v) for v in value]
    if isinstance(value, str) and _NUMBER.fullmatch(value):
        return float(value) if "." in value else int(value)
    return value


def _typed_filters(
    client: DgegPlantsClient, layer: str, value: Any
) -> dict[str, object] | None:
    """Read the ``--filters`` flag, with numbers for the layer's number fields.

    The server refuses a number field compared with quoted text
    (``processo = '1234'``). The field's type decides, not the look of the value,
    so a code made of digits in a text field stays text. The layer's
    fields are only read (one request) when a value is written as a number.

    Args:
        client: The client that sends the query.
        layer: The layer queried.
        value: See :func:`_filters`.

    Returns:
        Field to a value or a list of values, or ``None``.
    """
    filters = _filters(value)
    if filters is None or all(_numbers(v) == v for v in filters.values()):
        return filters
    fields = client.fields(layer)
    # A field name in any case is the same field in SQL.
    numeric = {str(f).lower() for f in fields["field"][fields["type"].isin(_NUMERIC)]}
    return {k: _numbers(v) if k.lower() in numeric else v for k, v in filters.items()}


def _csv(frame: pd.DataFrame) -> str:
    """Write a frame as CSV text for stdout, days without a time.

    Args:
        frame: The frame.

    Returns:
        The text without its last line break, since Fire prints one.
    """
    text = frame.to_csv(index=False, lineterminator="\n", date_format="%Y-%m-%d")
    return text.removesuffix("\n")


class DgegPlantsCLI:
    """Query DGEG's registries of power plants and energy installations."""

    def __init__(
        self,
        log_level: str = "WARNING",
        log_file: str | None = None,
        requests_per_second: float | None = None,
        cache_dir: str | None = None,
        no_cache: bool = False,
    ) -> None:
        """Capture options shared by every subcommand and set up logging.

        Args:
            log_level: Console log threshold: ``DEBUG``, ``INFO``, ``WARNING``
                (default, quiet) or ``ERROR``. Log lines go to stderr, so
                command output on stdout stays clean.
            log_file: Append a full DEBUG log with timestamps to this file.
            requests_per_second: Request rate; by default the most allowed
                (one a second). A slower rate is fine; a faster one is an
                error.
            cache_dir: Cache answers in this directory (off by default).
            no_cache: Do not use a cache, even with ``--cache-dir``.
        """
        configure_logging(
            _log, log_level, str(log_file) if log_file else None, flag=_CLI_HANDLER_FLAG
        )
        # Stored privately so Fire does not expose them as their own subcommands.
        self._requests_per_second = requests_per_second
        self._cache_dir = cache_dir
        self._no_cache = no_cache

    def _client(self) -> DgegPlantsClient:
        """Build a client configured with the shared options.

        Returns:
            A new :class:`DgegPlantsClient`.
        """
        cache_dir: CacheDir = None
        if self._cache_dir and not self._no_cache:
            cache_dir = str(self._cache_dir)
        return DgegPlantsClient(
            requests_per_second=self._requests_per_second, cache_dir=cache_dir
        )

    @staticmethod
    def layers() -> str:
        """List the layers, as CSV.

        Returns:
            One CSV row per layer.
        """
        return _csv(DgegPlantsClient.layers())

    def fields(self, layer: str) -> str:
        """Describe a layer's fields, as CSV.

        Args:
            layer: The layer's short name (``wind``, ``solar``...).

        Returns:
            One CSV row per field: name, type, label.
        """
        with self._client() as client:
            frame = client.fields(str(layer))
        return _csv(frame)

    def count(
        self,
        layer: str,
        filters: Any = None,
        start: str | None = None,
        end: str | None = None,
        where: str | None = None,
    ) -> int:
        """Count the records a query selects.

        Args:
            layer: The layer's short name.
            filters: ``field=a|b;other=c``.
            start: The first day or period kept (operating licence date).
            end: The last day or period kept.
            where: A further condition in ArcGIS SQL.

        Returns:
            The number of records.
        """
        with self._client() as client:
            return client.count(
                str(layer),
                _typed_filters(client, str(layer), filters),
                start=as_text(start),
                end=as_text(end),
                where=as_text(where),
            )

    def counts(
        self,
        layer: str,
        by: str,
        filters: Any = None,
        start: str | None = None,
        end: str | None = None,
        where: str | None = None,
    ) -> str:
        """Count records by group, as CSV.

        Args:
            layer: The layer's short name.
            by: Fields to group by, joined by commas (``distrito,concelho``).
            filters: ``field=a|b;other=c``.
            start: The first day or period kept.
            end: The last day or period kept.
            where: A further condition in ArcGIS SQL.

        Returns:
            One CSV row per group.
        """
        with self._client() as client:
            frame = client.counts(
                str(layer),
                str(by),
                _typed_filters(client, str(layer), filters),
                start=as_text(start),
                end=as_text(end),
                where=as_text(where),
            )
        return _csv(frame)

    def records(  # ruff: ignore[too-many-parameters, too-many-positional-parameters] - one flag per query option
        self,
        layer: str,
        filters: Any = None,
        start: str | None = None,
        end: str | None = None,
        where: str | None = None,
        fields: str | None = None,
        positions: bool = False,
    ) -> str:
        """Fetch records and return them as CSV text (stdout).

        Args:
            layer: The layer's short name.
            filters: ``field=a|b;other=c``.
            start: The first day or period kept.
            end: The last day or period kept.
            where: A further condition in ArcGIS SQL.
            fields: The fields to return, joined by commas (all by default).
            positions: Add ``latitude`` and ``longitude``.

        Returns:
            The records as CSV text.
        """
        with self._client() as client:
            frame = client.records(
                str(layer),
                _typed_filters(client, str(layer), filters),
                start=as_text(start),
                end=as_text(end),
                where=as_text(where),
                fields=as_text(fields),
                positions=bool(positions),
            )
        return _csv(frame)

    def to_file(  # ruff: ignore[too-many-parameters, too-many-positional-parameters] - one flag per query option
        self,
        output: str,
        layer: str,
        filters: Any = None,
        start: str | None = None,
        end: str | None = None,
        where: str | None = None,
        fields: str | None = None,
        positions: bool = False,
    ) -> str:
        """Write records to a file (``dgeg-plants to-file PATH LAYER``).

        The format follows the extension: ``.csv``, ``.xlsx``, ``.parquet`` or
        ``.json``.

        Args:
            output: The file to write.
            layer: The layer's short name.
            filters: See ``records``.
            start: See ``records``.
            end: See ``records``.
            where: See ``records``.
            fields: See ``records``.
            positions: See ``records``.

        Returns:
            A status line with the number of records written.
        """
        with self._client() as client:
            rows = client.to_file(
                output,
                str(layer),
                _typed_filters(client, str(layer), filters),
                start=as_text(start),
                end=as_text(end),
                where=as_text(where),
                fields=as_text(fields),
                positions=bool(positions),
            )
        return f"Wrote {rows} records to {output}"


def _text_arg(text: str) -> str:
    """Keep an argument's text as typed (Fire would read ``2024`` as a number).

    Args:
        text: The argument as typed.

    Returns:
        The same text.
    """
    return text


# Keep layers, filters, bounds and field names as typed.
set_parse_fns(
    DgegPlantsCLI,
    dict.fromkeys(
        ("layer", "filters", "start", "end", "where", "fields", "by"), _text_arg
    ),
)


def _checked(args: list[str]) -> list[str]:
    """Refuse an option that ``to-file`` does not have, before it writes.

    Fire says so only after the command has run: by then ``--strat 2024`` would
    have written the records of every year. The other commands are left to Fire.

    Args:
        args: The arguments, without the program name.

    Returns:
        The arguments; those that show the help of ``to-file`` if it is asked for
        anywhere, since Fire would show it only after writing the file.

    Raises:
        SystemExit: If the option is unknown; Python prints the message to stderr
            and exits with code 1.
    """
    own = args[: args.index("--")] if "--" in args else args
    if not {"to-file", "to_file"} & set(own):
        return args
    if {"--help", "-h"} & set(own):
        return ["to-file", "--help"]
    commands = (DgegPlantsCLI, DgegPlantsCLI.to_file)
    known = {name for c in commands for name in inspect.signature(c).parameters}
    known.discard("self")
    # Fire also takes a first letter (-e for --end) and --nopositions.
    known |= {name[0] for name in known} | {f"no{name}" for name in _BOOL_FLAGS}
    for option in (arg.partition("=")[0] for arg in own if _OPTION.match(arg)):
        if option.lstrip("-").replace("-", "_") not in known:
            msg = f"Error: to-file has no option {option}."
            raise SystemExit(msg)
    return args


def main(argv: list[str] | None = None) -> Any:
    """Entry point for the ``dgeg-plants`` console script.

    Args:
        argv: Optional argument list; defaults to ``sys.argv`` when ``None``.
            Passing a list lets tests drive the CLI without touching argv.

    Returns:
        Whatever the invoked subcommand returns (also printed by Fire).

    Raises:
        SystemExit: With code 1 after printing a concise message for an expected
            error (a server failure or refusal, network failure, invalid
            arguments, an output path that cannot be written) or for an option
            that ``to-file`` does not have.
    """  # ruff: ignore[extraneous-docstring-exception] - raised by wrapkit's run
    return run(
        DgegPlantsCLI,
        name="dgeg-plants",
        logger=_log,
        expected=(
            DgegPlantsError,
            QuotaExhausted,
            ValueError,
            requests.RequestException,
            OSError,
        ),
        argv=_checked(list(sys.argv[1:] if argv is None else argv)),
        bool_flags=_BOOL_FLAGS,
    )


def _utf8_pipes() -> None:
    """Write UTF-8 to stdout and stderr when they are pipes or files.

    On Windows, Python writes to a pipe or a file in the ANSI code page
    (cp1252), so Portuguese text piped to another program or redirected to a
    file could arrive garbled. An interactive console is left alone: Python
    already writes Unicode to it.
    """
    for stream in (sys.__stdout__, sys.__stderr__):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")


def cli() -> None:
    """Run the ``dgeg-plants`` console script (and ``python -m dgeg_plants``).

    The console-script wrapper passes the entry point's return value to
    ``sys.exit``, which would print a command's output a second time, to
    stderr, and exit with status 1. Fire has already printed it, so it is
    dropped here and a successful command exits 0. Piped output is UTF-8.
    """
    _utf8_pipes()
    main()
