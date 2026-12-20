# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
