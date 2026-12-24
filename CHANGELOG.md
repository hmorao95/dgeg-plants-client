# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Require wrapkit 0.11 (`wrapkit>=0.11,<0.12`).

### Fixed

- `count`, `counts`, `records` and `to_file` with a full day as `end`
  (`"2024-06-15"`, or `--end 2024-06-15`) left out that last day, and the same
  day as `start` and `end` was refused with "start is after end". The day is
  now kept, as documented, with or without a time (`"2024-06-15T18:30"`). A
  `date` or a period (`"2024-06"`) as `end` was not affected. If you saved
  records or counts fetched with a day written as text, fetch them again: they
  miss that day.
- On the command line, `--filters` on a number field (`"processo=1234"`) always
  failed: the value went out as text, which the server refuses. The value is
  now sent as a number when the layer describes the field as one; digits in a
  text field (`subparque=2`) stay text. `count` with a filter value written as
  a number sends one more request, to read the layer's fields.

## [0.1.0] - 2026-12-20

### Added

- `DgegPlantsClient`, a client of the Direção-Geral de Energia e Geologia's
  ArcGIS map server
  (`https://servergeo.dgeg.gov.pt/arcgis/rest/services/Visualizadores`) for
  eight layers: wind, solar, hydro, thermal and cogeneration power plants,
  collective self-consumption schemes, biogas consumers and natural-gas
  filling stations. Built on wrapkit's `BaseClient`:
  - `layers` lists the layers; `fields` describes a layer's fields.
  - `count` counts records; `counts` counts them by group on the server.
  - `records` fetches records page by page, filtered by field values, by
    the operating licence's date and by any ArcGIS SQL condition, as typed
    pandas or polars frames, with dates read as Lisbon days and, with
    `positions=True`, `latitude` and `longitude`.
  - `to_file` writes CSV, Excel, Parquet or JSON.
  - One request a second, retries of transient failures, an opt-in on-disk
    cache.
- The `dgeg-plants` command line (`layers`, `fields`, `count`, `counts`,
  `records`, `to-file`).

[Unreleased]: https://github.com/hmorao95/dgeg-plants-client/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/hmorao95/dgeg-plants-client/releases/tag/v0.1.0
