# dgeg-plants-client

[![PyPI](https://img.shields.io/pypi/v/dgeg-plants-client.svg)](https://pypi.org/project/dgeg-plants-client/)
[![CI](https://github.com/hmorao95/dgeg-plants-client/actions/workflows/ci.yml/badge.svg)](https://github.com/hmorao95/dgeg-plants-client/actions/workflows/ci.yml)
[![Docs](https://github.com/hmorao95/dgeg-plants-client/actions/workflows/docs.yml/badge.svg)](https://github.com/hmorao95/dgeg-plants-client/actions/workflows/docs.yml)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-checked-2a6db2.svg)](https://mypy-lang.org/)
[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit)](https://github.com/pre-commit/pre-commit)
[![zizmor](https://img.shields.io/badge/%F0%9F%8C%88-zizmor-white?labelColor=white)](https://zizmor.sh/)
[![Keep a Changelog](https://img.shields.io/badge/changelog-Keep%20a%20Changelog-orange.svg)](https://keepachangelog.com)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](https://opensource.org/license/mit)

A typed Python wrapper for the registries of power plants and other energy
installations that the Direção-Geral de Energia e Geologia (DGEG) publishes
on its ArcGIS map server
(`https://servergeo.dgeg.gov.pt/arcgis/rest/services/Visualizadores`). Eight
layers, with their sizes on 19 December 2026:

| `layer` | Service | Rows | What a row is |
|---|---|---:|---|
| `wind` | Centrais Eólicas (`CE`) | 2,886 | a turbine block of a wind farm |
| `solar` | Centrais Solares (`CS`) | 751 | a block of a solar plant or storage |
| `hydro` | Centrais Hídricas (`CH`) | 189 | a hydro plant, small or large (a few have several rows) |
| `thermal` | Centrais Térmicas (`CT`) | 17 | a block of a thermal plant |
| `cogeneration` | Centrais Cogeração (`CC`) | 24 | a cogeneration plant or block |
| `self_consumption` | Autoconsumo Coletivo (`ACC`) | 1,038 | a collective self-consumption scheme |
| `biogas` | Consumidores Biogás (`Biogas`) | 56 | a biogas consumer |
| `cng_stations` | Posto enchimento GNV (`PEGNV`) | 31 | a natural-gas vehicle filling station |

The power-plant layers give the licensing process number, the plant's and
sub-park's names, the owner, the type and subtype of installation, the
production and operating licences and their dates, the generator,
installed and grid-connection capacities, the municipality and the
district. DGEG's fuel-station layer is left out: prices and stations are in
the DGEG fuel-price API.

This wrapper:

- Lists the layers (`layers`) and describes their fields (`fields`).
- Counts records (`count`) and counts them by group on the server
  (`counts`: by district, type, licence... in one request).
- Fetches records (`records`) filtered by field values, by the operating
  licence's date and by any ArcGIS SQL condition, page by page, optionally
  with each record's position (`positions=True`).
- Returns typed pandas (or polars) frames: whole numbers as `Int64`,
  decimals as `float64`, dates as days, text trimmed.
- Writes CSV, Excel, Parquet or JSON.
- Sends at most one request a second, retries transient failures and can
  cache answers on disk (off by default).
- Is fully typed (strict `mypy` and `ty`, PEP 561 `py.typed`).

No API key required. The data are under CC BY 4.0: see
[Data and terms](#data-and-terms).

## Installation

```bash
pip install dgeg-plants-client
# or
uv add dgeg-plants-client
```

The development version installs from GitHub:
`pip install git+https://github.com/hmorao95/dgeg-plants-client`.

For polars output, add the `polars` extra
(`pip install "dgeg-plants-client[polars]"`).
Python 3.12 or later.

## Usage

```python
from dgeg_plants import DgegPlantsClient

# Use as a context manager so the HTTP session is closed for you.
with DgegPlantsClient() as client:
    # The layers (no request) and a layer's fields.
    client.layers()
    client.fields("wind")

    # How many solar blocks got their operating licence in 2025?
    client.count("solar", start="2025", end="2025")

    # Solar blocks by district and kind (plant or storage): one request.
    client.counts("solar", ["distrito", "tipo_central"])

    # Every wind block in Viseu, with its position.
    viseu = client.records("wind", {"distrito": "Viseu"}, positions=True)

    # Small and large hydro plants, a few fields.
    hydro = client.records(
        "hydro",
        fields=[
            "processo",
            "nome",
            "subtipo_instalacao",
            "data_exploracao",
            "potencia_ligacaokva",
            "concelho",
        ],
    )

    # Any condition in ArcGIS SQL.
    large = client.records("solar", where="potencia_ligacaokva >= 50000")
```

**Filters** map a field to a value or a list of values. Field names are
those of `fields()` (`distrito`, `concelho`, `tipo_instalacao`,
`subtipo_instalacao`, `tipo_central`, `lic_exploracao`, `proprietario`...).
Text is compared on the server as written, case and accents included
(`{"distrito": "Viseu"}`; `"VISEU"` finds nothing); use `where` with `LIKE`
or `UPPER` for looser matches (`"UPPER(proprietario) LIKE '%ENERGIA%'"`).
Give a number field a number (`{"processo": 1234}`): the server refuses quoted
text there. The command line does it for you (`--filters "processo=1234"`).
The values can come from a frame: a number or a day read from it, or a whole
column or array (`{"processo": viseu["processo"]}`). Missing values in a list are
left out, with a warning; `where="processo IS NULL"` selects the records without
a value. An empty list is an error.

**`start` and `end`** take a day (`"2024-06-15"`, a `date`), a year (`2024`) or
a period (`"2024"`, `"2024-Q2"`, `"2024-06"`); a day given as `end` is the last
one kept, and a period is kept whole. Write a day year first: `"01/11/2026"`
can be read in two ways and is refused, while `"30/11/2026"` is taken. The bounds
select on the operating licence's date (`data_exploracao`) and leave out records
without one. Only the power-plant layers have it; the other three refuse bounds.

## Output

`records` returns one row per record, the fields in the server's order
with the server's names:

- **whole numbers** (process numbers, ids) as `Int64`; **decimals**
  (capacities, areas, coordinates) as `float64`;
- **dates** (`data_lic_producao`, `data_exploracao`) as days, at midnight
  without a time zone. DGEG stores a day as its Lisbon midnight in UTC
  (23:00 the day before in summer); the client gives the day meant;
- **text** trimmed of outer spaces, empty text missing;
- **positions** with `positions=True`: `latitude` and `longitude` in WGS
  84: the point, or the centre of the outline of a block. The `biogas` and `cng_stations` layers also carry their own
  coordinates as fields.

`counts` returns one row per group: the group fields and `records`. The group
fields have the server's names, in lower case however you typed them, and the
types above. Records without a value are one group, with the value missing, and
groups that differ only in outer spaces are added up.

**Adding up capacity.** On 19 December 2026 the power-plant layers held one
row per block, not per plant. A wind farm's blocks share its `processo`
and `subparque`, and the capacity fields (`potencia_instaladakva`,
`potencia_ligacaokva`) repeat the sub-park's capacity on each of its
blocks, while `potencia_geradorkw` is a generator's. Summing a capacity
field over rows counts a sub-park once per block. Collapse rows to one per
(`processo`, `subparque`) before adding up, and check the result: some
sub-parks have rows that differ in capacity, dates or licence, for
over-equipment (`sobreequipamento`) and hybrid installations
(`tipo_instalacao`). Capacities are in kVA (installed and connection) and
kW (generator). `counts` therefore counts rows and adds up nothing.

**Licences.** In the wind and solar layers, `lic_exploracao` is
`LicExploracao` for a block with an operating licence and missing for one
that has only a production licence (`lic_producao`); the hydro layer also
uses `Licenciado` and `LicProducao`. A missing `data_exploracao` marks a
block without an operating licence: the solar layer holds many licensed
plants not yet in operation.

### Requests per call

`count` and `counts` send one request. `records` sends one per 2,000
records (`PAGE_SIZE`): the wind layer is two requests. `fields`, and
`records` and `counts` the first time a layer is used, send one more to
read the layer's description, kept for the client's life. On the command
line, `count` also reads it when a `--filters` value is written as a number.

## Files

```python
with DgegPlantsClient() as client:
    client.to_file("wind.parquet", "wind")
    client.to_file("solar_faro.csv", "solar", {"distrito": "Faro"}, positions=True)
```

The format follows the extension: `.csv`, `.xlsx`, `.parquet` or `.json`.

Text is written as the server sends it. A spreadsheet reads a CSV cell that
starts with `=`, `+`, `-` or `@` as a formula, so a plant's name could run as one:
to open the data in Excel, write `.xlsx`, where text stays text.

## Cache

Answers can be kept on disk for six hours:
`DgegPlantsClient(cache_dir="cache")`, or wrapkit's `DEFAULT_CACHE_DIR` for
`~/.cache/dgeg_plants`. The cache is off by default. An error that the server
sends is never kept.

## Request limits

The map server publishes no request limit and sends no rate-limit headers.
The client sends at most one request a second (`RATE_LIMIT`; a slower
`requests_per_second` is allowed, a faster one is refused) and retries 429,
500, 502, 503 and 504 answers and dropped connections with backoff.

## Command line

```bash
# What the layers hold
dgeg-plants layers
dgeg-plants fields solar
dgeg-plants count wind --start 2020

# Counts by group, computed on the server
dgeg-plants counts solar "distrito,tipo_central"
dgeg-plants counts hydro subtipo_instalacao

# Records to stdout as CSV (values of a field joined by |, fields by ;)
dgeg-plants records wind --filters "distrito=Viseu|Guarda" --start 2015
dgeg-plants records solar --where "potencia_ligacaokva >= 50000" --fields "processo,nome,potencia_ligacaokva"

# Files; positions, a full debug log, a cache
dgeg-plants to-file wind.parquet wind --positions
dgeg-plants records hydro --log-level info --log-file dgeg_plants.log
dgeg-plants --cache-dir .cache counts wind distrito
```

## Logging

The package logs to the `dgeg_plants` logger (requests at DEBUG, retries at
WARNING). The command line prints warnings to stderr by default; set
`--log-level info` or `debug`, and `--log-file` for a full log.

## Errors

- `QueryError`: the server refused the query, usually for an unknown field
  name or a malformed `where` (`code`, `message`, `details`). ArcGIS sends
  these with HTTP 200.
- `DgegPlantsHTTPError`: the server answered with an error status
  (`status_code`, `url`, `detail`).
- `BlockedError`: the server answered with a web page instead of data.
- `DgegPlantsError`: the base class, also raised for an answer that is not
  the expected JSON, for grouped counts that the server cut at its limit or sent
  without the field asked for, and for a page of records that brings none that is
  new though more were due.
- `ValueError`: a bad argument (an unknown layer, a filter key that is not
  a field name, an empty list of values or fields, a bound that cannot be read
  or can be read in two ways, `start` after `end`, bounds on a layer without
  dates).

The command line prints these as one line and exits with status 1.

## Layout

<!-- docs-layout-start -->

```text
src/dgeg_plants/
  __init__.py     public API (re-exports) and __version__
  __main__.py     only runs cli.cli, for `python -m dgeg_plants`
  cli.py          the python-fire CLI and the console-script entry point cli()
  client.py       DgegPlantsClient; the only module that makes HTTP requests
  exceptions.py   DgegPlantsError and its subclasses
  layers.py       the eight layers (LAYERS) and the where-clause builder
tests/
  __init__.py     makes tests a package (tests import conftest's helpers)
  conftest.py     made-up answers in ArcGIS's format; HTTP is stubbed
  test_cli.py     the command line
  test_client.py  the client
  test_exceptions.py  the exception classes
  test_layers.py  the layers and the where clauses
  test_live.py    one live check against the map server, deselected by default
  test_metadata.py  versions agree, the package ships typed
docs/             Sphinx site: index, installation, usage, layout, api, changelog
examples/         runnable examples (they call the live server)
```

`client.py` imports `exceptions` and `layers`, never `cli`. The client is
built on `wrapkit.client.BaseClient`, which owns the session, the throttle,
the retries and the cache.

<!-- docs-layout-end -->

## Documentation

The full documentation (this guide and the API reference) is at
<https://hmorao95.github.io/dgeg-plants-client/>. It is built with Sphinx from `docs/`:

```bash
uv run --isolated --python 3.13 --group docs sphinx-build docs docs/_build/html
```

## Development

```bash
git clone https://github.com/hmorao95/dgeg-plants-client.git
cd dgeg-plants-client
uv sync
uv run pytest                      # never calls the server
uv run pytest -m live --no-cov     # one smoke test against the server
```

The tests serve made-up answers in ArcGIS's format; see `AGENTS.md` for
the quality gate and the conventions.

## Citation

If you use this package, please cite it (see CITATION.cff):

> Morão, H. (2026). *dgeg-plants-client* (version 0.1.0). https://github.com/hmorao95/dgeg-plants-client

Please also credit the data source, DGEG.

## Data and terms

The MIT License covers this code only, not the data. The layers are
published by the Direção-Geral de Energia e Geologia. DGEG's records on
dados.gov.pt, whose resources are the WMS and WFS services of these same
layers (for example "Centrais Eólicas"), carry the
[Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/)
licence (read on 19 December 2026). The map server itself states no
licence.

CC BY 4.0 lets you share and adapt the data, also commercially, if you
credit the source, link the licence and say whether you changed the data.
This wrapper changes the form, not the content: it trims text, turns dates
and numbers into typed values, reads stored dates as Lisbon days, and with
`positions=True` adds `latitude` and `longitude` computed from the map
geometry. Say so if you publish data fetched with it.

For example: "Source: DGEG, Centrais Eólicas (servergeo.dgeg.gov.pt),
accessed on 19 December 2026, CC BY 4.0."

**Personal data.** Most owners are companies, but an owner can be a
private person, and the `biogas` layer gives owners' names with street
addresses. A licence on the data does not lift the GDPR: do not publish
records that identify people.

The package ships no data, and its tests use made-up values only. Not
affiliated with or endorsed by DGEG.
