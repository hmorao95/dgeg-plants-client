# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Require wrapkit 0.11 (`wrapkit>=0.11,<0.12`).
- `counts` returns its group columns under the server's names (lower case), as
  `records` does, whatever the case they were asked for in. Code that asks for
  `"Distrito"` and reads the column `Distrito`, which was empty, must read
  `distrito`.
- `records` with a choice of `fields` also asks the server for the object id, to
  check the pages, and leaves it out of the result unless you asked for it. An
  archive of answers made with wrapkit's `WRAPKIT_SNAPSHOT=record` holds no
  answer to such a call yet: record it again.
- An empty choice of fields (`fields=[]`, `--fields ""`) is a `ValueError`. It
  returned every field, which for `biogas` includes the owners' addresses.
- `start` and `end` refuse text that is not one day or period in one way only,
  and `--filters` refuses a field given twice; see below.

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
- `counts` with a field name in another case than the server's (`"Distrito"`,
  `counts wind DISTRITO`) gave the right numbers beside an empty group column.
- `counts` by a date field gave milliseconds since 1970 (`1471564800000.0`)
  instead of days. Group columns are now typed as in `records`: days, whole
  numbers, trimmed text. The records without a date stay one group, with a
  missing day, and groups that differ only in outer spaces are added up.
- `counts` did not look at the server's mark for an answer cut at its limit. Such
  an answer is now an error. No layer is large enough for it today.
- With a cache folder, an error that the server sends with HTTP 200 was kept, so
  the same call repeated it for six hours. Errors are no longer cached, and one
  already in the cache is not used: the server is asked again.
- Filter values taken from a frame or an array were refused (whole numbers, a
  column, an array) or sent as text that is not SQL (`np.float64(2500.5)`). A
  list of values can now be a column, an array or any iterable of numbers, days
  or text. Missing values in it, `None` included, are left out with a warning,
  each value is sent once, and a whole number held as a decimal (`4.0`) is
  written `4`. A list with nothing but missing values, and NaN or infinity as a
  single value, are a `ValueError`.
- `records` and `to_file` did not notice a page of records that the server sent
  twice: its rows came twice and those of the page in its place were missing. A
  server that sent the same page again and again kept them busy for up to a
  thousand requests, and an empty page in the middle ended the table early. A
  page without a new record is now an error if it holds records or if more were
  due. None of this was seen on DGEG's server.
- `start` and `end` read `01/11/2026` month first, as 11 January, `24-06-15` as
  24 June 2015, `2024-T2` and `2T2024` as February, and `2Q2024` as 1 April.
  Such text is now a `ValueError` that shows the form to use. `30/11/2026`,
  which has one reading, is still accepted.
- `end="now"` and `end="today"` left out today in some runs.
- On the command line, a field given twice in `--filters`
  (`"distrito=Viseu;distrito=Guarda"`) used only the last value, without a
  message. It is now an error that shows the form for several values,
  `distrito=a|b`.
- `to-file` with a misspelt option (`--strat 2024`) wrote the file without it and
  only then said that the option does not exist. It now says so before any
  request. With `--help` after the path and the layer it also wrote the file; it
  now only shows its help.
- The command line printed an empty line after its CSV.
- With pandas 2.2, a date column with missing values stopped `records` with a
  `FloatingPointError` in some runs.

**Saved results to make again**

- Results of `counts` with a group column that has no value in any row, under a
  name that is not in lower case (`Distrito`): the name was typed in another case.
- Output of a command that gave a field twice in `--filters`: it covers the last
  value only.
- Files that `to-file` wrote although the command then failed with "Could not
  consume arg": the misspelt option was not applied.
- Records and counts fetched with `start` or `end` as a day such as `01/11/2026`
  with both numbers up to 12, a day with a year of two digits, or a quarter such
  as `2024-T2` or `2Q2024`: they can begin or end on another day. The bound in
  your code or command tells.
- Records and counts fetched with `end="now"` or `end="today"`: they may miss the
  day they were fetched on.
- Records and counts fetched with a full day written as text for `end`
  (`"2024-06-15"`): they miss that day, as said above.
- Records of `wind`, the only layer of more than one page, in which an `objectid`
  comes twice, or with exactly 2,000 or 4,000 rows where `count` with the same
  filters gives another number: a page came twice or was empty.

Date columns of `counts` with numbers such as `1471564800000` need no new request:
`(pd.to_datetime(column, unit="ms") + pd.Timedelta(hours=12)).dt.floor("D")` gives
the days.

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
