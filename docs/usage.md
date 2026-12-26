# Usage

## Getting started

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
        fields=["processo", "nome", "subtipo_instalacao", "data_exploracao",
                "potencia_ligacaokva", "concelho"],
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
