# Agent guide

Instructions for AI coding agents working in this repository. Human contributors
may find it useful too.

## What this is

`dgeg-plants-client` (import name `dgeg_plants`, command `dgeg-plants`) is a
small, typed Python wrapper for the registries of power plants and other
energy installations that the Direção-Geral de Energia e Geologia (DGEG)
publishes on its ArcGIS map server
(`https://servergeo.dgeg.gov.pt/arcgis/rest/services/Visualizadores`):
wind, solar, hydro, thermal and cogeneration plants, collective
self-consumption schemes, biogas consumers and natural-gas filling
stations. It lists the layers, describes their fields, counts records and
counts them by group on the server, and fetches records as typed pandas or
polars frames, with file export, an opt-in on-disk cache and a python-fire
CLI.

Layout:

- `src/dgeg_plants/`: the package.
  - `client.py`: `DgegPlantsClient`, the whole HTTP and data layer
    (`layers`, `fields`, `count`, `counts`, `records`, `to_file`), built on
    wrapkit's `BaseClient`, which owns the session (`close`, `with`), the
    User-Agent, the base URL, the timeout, the retries, the disk cache and
    the throttle. Also the paging, the typing by field definitions
    (`_typed`, `_days`), the positions (`_centre`) and the date bounds.
  - `layers.py`: the frozen dataclass `Layer`, the eight layers
    (`LAYERS`), `layer_of`, and the building of `where` clauses
    (`sql_text`, `where_clause`).
  - `exceptions.py`: `DgegPlantsError` and its subclasses.
  - `cli.py`: the Fire CLI (`DgegPlantsCLI`; `main`, which returns the
    command's value for callers and tests; `cli`, the console-script entry
    point (`dgeg_plants.cli:cli`), which returns `None` so a successful
    command exits 0 and switches redirected stdout/stderr to UTF-8).
    `_checked` refuses an option that `to-file` does not have before the file is
    written; Fire would do so only afterwards.
  - `__main__.py`: only runs `cli()`, for `python -m dgeg_plants`.
  - `__init__.py`: re-exports the public API and defines `__version__`;
    `py.typed` marks the package typed.
- `tests/`: network-mocked pytest suite, one file per module.
  `tests/conftest.py` builds every answer from **made-up** data in ArcGIS's
  format (no recorded answers are stored). `test_live.py` is the one
  optional live smoke test (marker `live`, deselected by default).
- `docs/`: the Sphinx site (built in CI, published to GitHub Pages).
- `examples/`: runnable examples (they call the live server).

Shared plumbing comes from [`wrapkit`](https://github.com/hmorao95/wrapkit),
from PyPI (`wrapkit>=0.11,<0.12` in `pyproject.toml`): the client base class
(`wrapkit.client.BaseClient`), the package logger and CLI logging, the CLI
runner (`wrapkit.cli.run`) with `as_text` and `set_parse_fns`, the period
bounds (`wrapkit.frames.period_start`, `period_end`), the disk cache,
retries, the throttle and the User-Agent, polars conversion and every file
write (`wrapkit.io.write_frame`; write files only through it). Fix shared
bugs there, release it to PyPI, then raise the bound here. These stay here:
the server's address and request rate, the layers, the `where` building,
the paging, the typing and the date reading. wrapkit has no ArcGIS builder
yet; rnal-client has the same ArcGIS code, and both are candidates to move
onto one if it is added.

## Setup

Managed with [uv](https://docs.astral.sh/uv/). One command:

```bash
uv sync
```

`.python-version` pins the local environment to Python 3.12, the minimum
supported version. CI sets `UV_PYTHON` for each job (3.12 for the checks,
3.12 and 3.13 for the tests). Keep that variable.

On Windows, deep checkout paths break mypy and deptry ("filename too long"):
run `git config core.longpaths true`, and if needed point uv at a short
environment path with `UV_PROJECT_ENVIRONMENT`.

Run anything through `uv run`:

```bash
uv run dgeg-plants layers
uv run python -m dgeg_plants --help
```

The map server is public: no API key or other secret is needed, for live
use or for the tests.

## Quality gate (must pass before every commit)

CI runs exactly these; run them locally first:

```bash
uv run ruff check .
uv run ruff format --check .
uv run codespell src tests docs README.md CHANGELOG.md
uv run deptry src
uv run interrogate -c pyproject.toml src tests         # docstring coverage >= 95%
uv run mypy                                             # strict
uv run ty check
uv run pytest                                           # also checks pyproject == CITATION == README
uv run python -m wrapkit.layout check                   # the shared wrapper layout
uv run --isolated --python 3.13 --group docs sphinx-build -W --keep-going -b html docs docs/_build/html   # docs build, warnings are errors
uv lock --check
```

`uv run pytest` also enforces test coverage >= 95% (`fail_under` in
`[tool.coverage.report]`) and deselects the live test (`-m 'not live'` in
`addopts`; run it with `uv run pytest -m live --no-cov`, four requests, a few
seconds). The docs build runs in its own workflow
(`.github/workflows/docs.yml`), on Python 3.13: the `docs` group needs it
(`[tool.uv.dependency-groups]`), because Sphinx for 3.12 holds docutils at a
version with known vulnerabilities. `docs/usage.md` mirrors the README from
"Usage" to "Errors": keep them in step when a feature changes.

`uvx pre-commit run --all-files` runs the hooks in `.pre-commit-config.yaml`
(install them once with `uvx pre-commit install`). Besides ruff, codespell,
mypy, ty and the whitespace checks, they validate `pyproject.toml`
(validate-pyproject), keep `uv.lock` in step with it (uv-lock), and check the
workflows with zizmor, actionlint and check-github-workflows. Every hook is
pinned to a commit SHA; the ruff and codespell hooks match the versions in
`uv.lock`.

Do not weaken the gate to make it pass. Fix the code, or if a rule is genuinely
wrong for a case, add a narrowly-scoped ignore with a comment explaining why.

## The map server, as found

Checked live on 19 December 2026 (the folder's services, every plant
layer's description, counts, grouped statistics, where clauses, every row
of the plant layers, geometry in WGS 84, the dados.gov.pt records).

### Limits and terms

- **No published limit:** no rate-limit headers, no `robots.txt` (404).
  `RATE_LIMIT = RateLimit(requests_per_second=1.0)` is the client's choice;
  keep every request behind the throttle and never raise it. 429, 500,
  502, 503 and 504 are retried with backoff.
- **Refused queries** come back with HTTP 200 and `{"error": {"code": 400,
  "extendedCode": ..., "message": "Unable to complete operation.",
  "details": []}}` (a malformed `where`, for example); `_check` raises
  `QueryError`.
- `BlockedError` is raised for an HTML answer; none was seen. Never add code
  that tries to get past a block. The client sends only the requests a user
  asks for; do not add crawling (fetching every layer unprompted).
- **Licence:** CC BY 4.0. DGEG's 19 records on dados.gov.pt are all
  `cc-by`, and their resources are the WMS and WFS services of these layers
  (for example "Centrais Eólicas"). The map server states no licence. The
  README asks for credit and says what the client changes.
- **Personal data:** owners are mostly companies; `biogas` gives owners'
  names with street addresses. The README warns about the GDPR. Never
  commit any record: the tests use made-up data, as in every wrapper.

### Layers

- **Server:** ArcGIS 11.3. Each service of the `Visualizadores` folder has
  one layer, `0`. `maxRecordCount` is 2,000 to 5,000 by layer
  (`PAGE_SIZE` = 2,000); pagination, statistics, `orderByFields` and
  standardized SQL are supported. An answer cut by `resultRecordCount` carries
  `exceededTransferLimit: true`; a page that holds just the records left does not,
  nor does the empty page after it (hydro layer, 26 December 2026).
- **Field names** are accepted in any case and come back in lower case, in
  `fields` and in every record (wind layer, 25 December 2026).
- **Plant layers** (`CE` wind 2,886 rows, `CS` solar 751, `CH` hydro 189,
  `CT` thermal 17, `CC` cogeneration 24): `objectid`, `processo`
  (integer), `nome`, `subparque` (CE, CS), `proprietario`,
  `tipo_instalacao` (`Autonomo`, `Hibridizacao`, `Hibrido`...),
  `subtipo_instalacao` (CH: `Mini-hidrica`, `Grande hidrica`), `tipo_central`
  (CS: `CS`, `Armazenamento`), `sobreequipamento` (`Sim`/`Nao`),
  `lic_producao`, `data_lic_producao`, `lic_exploracao` (`LicExploracao` or
  null; CH also `Licenciado`, `LicProducao`), `data_exploracao`,
  `potencia_geradorkw`, `potencia_instaladakva`, `potencia_ligacaokva`,
  turbine-block fields (`conjunto_aerogerador`, `bloco_aerogerador`,
  `raio_pa`, `area_bloco`, `area_total`), `concelho`, `distrito`,
  `inspireid`, `thematicis`. Wind geometry is block outlines
  (`rings`); `PEGNV` geometry is points.
- **Rows are blocks:** CE has 411 (`processo`, `subparque`) groups for
  2,886 rows; CS 337 groups, CH 159, CT 12, CC 17. Installed and
  connection capacity repeat per sub-park on each block, but some groups
  differ within (capacity, dates, licence, `sobreequipamento`), so the
  client does not collapse rows and `counts` adds no capacity. The README
  explains this.
- **Other layers:** `ACC` (1,038): `n_cadastro`, `tipologia`, `egac`
  (the supplier), `potencia_instalada_kw`, `substacao`, `raio_m`,
  `concelho`, `distrito`. `Biogas` (56): `x_coord`, `y_coord`,
  `designacao`, `proprietario`, `potencia`, `rua`, `local`, `concelho`,
  `nut_1`, `obs`. `PEGNV` (31, points): `ref_dgeg`, `utilizacao`,
  `combustivel`, `freguesia`, `concelho`, `x_m`, `y_m`. No dates.
- **Left out:** `PACVR` (3,379 fuel stations, brand and position only:
  the dgeg-fuel-api client covers stations and prices), `UPP` (empty),
  `CBE` (biomass), `Minas`, `DistribuicaoGas`, `ServidaoRestricoes`,
  `lim1`.
- **Dates** are milliseconds since 1970: a day is stored as its Lisbon
  midnight in UTC (23:00 the day before in summer, 00:00 in winter; a 1900
  date carries Lisbon's old mean-time offset). `_days` adds twelve hours
  and keeps the day. `where_clause` selects days with `TIMESTAMP` literals
  at noon UTC, which every stored day falls between. A grouped count gives a
  summer day as 00:00 in UTC, not 23:00 the day before; `_days` reads both. The
  server reads literals in London time, so `data_exploracao = DATE '2016-08-19'`,
  or the same day as a `TIMESTAMP`, finds the blocks stored at 23:00 on the 18th
  (25 December 2026). In the winters of 1992 to 1996 Lisbon was an hour ahead of
  London; a day of them is stored as London's midnight (30 November 1994 at 00:00
  in UTC), so that filter finds it too (26 December 2026).
- **Where clauses:** string equality is case-sensitive (`distrito =
  'viana do castelo'` finds nothing); `LIKE`, `UPPER`, `IN (...)`,
  `DATE` and `TIMESTAMP` literals work.
- **Positions:** `outSR=4326` gives degrees; the whole wind layer with
  outlines was 4.5 MB.

## Conventions

- **Docstrings**: Google style: a summary line, an explanatory paragraph where
  useful, then `Args:` / `Returns:` / `Raises:`. `interrogate` and the ruff
  `D`/`DOC` rules enforce this. Comment non-obvious lines.
- **Typing**: `mypy --strict` and `ty check` must pass; annotate everything.
  `from __future__ import annotations` is on. `records` is overloaded on
  `as_polars` so callers get `pd.DataFrame` or `pl.DataFrame`.
- **Exceptions**: assign the message to a `msg` variable, then `raise` (ruff
  `EM`). Package errors derive from `DgegPlantsError`; bad arguments (an
  unknown layer, a filter key that is not a field name, an empty list of values
  or fields, a bound that cannot be read or can be read in two ways, a reversed
  range, bounds on a layer without dates) are `ValueError`.
- **HTTP**: every request goes through `DgegPlantsClient._get`, which adds
  `f=json`, hands it to `BaseClient._send` with `cache=True` (cache lookup,
  retries, the throttle) and decodes the JSON (`_answer`). `_check` maps a web
  page, an error status, an ArcGIS error object (`QueryError`) and anything but
  a JSON object to the package's errors before the answer is cached; an error
  found in an older cache is asked again. The User-Agent is `BaseClient`'s
  (`distribution = "dgeg-plants-client"` and its installed version), sent even
  through a caller's session (`force_user_agent`). Do not name a method `_url`:
  `BaseClient` has one.
- **Queries**: filters become `field = 'value'` or `field IN (...)` through
  `sql_text`, which doubles quotes and takes NumPy's and pandas' values; filter
  keys must be plain names. Any iterable but a dict or a table is a list of
  values; missing ones are left out with a warning. `where` is the caller's own
  SQL, added in parentheses. The command line's `--filters` values are text:
  `_typed_filters` turns those of the layer's number fields into numbers, by the
  field's type, never by the value alone. Records are paged by `PAGE_SIZE` in
  object-id order until a short page without `exceededTransferLimit` (`_pages`).
  The object id is always asked for, and left out of the frame unless the caller
  chose it: a page without a new one is an error, unless it is the empty page
  after the last record.
- **Types**: `_typed` types each column of records and grouped counts by the
  answer's field definitions (integers `Int64`, decimals `float64`, dates as
  days, text trimmed and empty text missing). `_grouped` matches the group
  fields to the answer's names without regard to case and adds up groups that
  are equal once trimmed; `counts` refuses an answer marked as cut.
  `positions=True` adds `latitude` and `longitude`
  (`_centre`: the point or the centre of the extent). Keep the server's
  field names, order and codes; do not translate or decode them, and do
  not collapse rows.
- **Bounds**: `start` and `end` take days, years or periods (wrapkit's
  `period_start` and `period_end`; `period_end` returns a day as it is, so
  `_days_of` keeps that day) and select on `Layer.date_field`. `_days_of` refuses
  a day with two readings (`01/11/2026`) and text that pandas misreads
  (`24-06-15`, `2024-T2`, `2Q2024`).
- **Cache**: off by default (`cache_dir=None`). A caller opts in with a folder
  or wrapkit's `DEFAULT_CACHE_DIR` (`~/.cache/dgeg_plants`); six-hour TTL. Keep
  the default off.
- **Secrets**: none are needed.
- **Line length**: formatter targets 88; `E501` allows up to 150.
- **Imports**: fire is imported lazily (inside wrapkit's `run`) on purpose.

## Writing for human readers

Code comments, docstrings, docs, changelog entries, commit messages and PR
descriptions are read later by people who were not in the session that wrote
them. Write for those readers.

- Base public text on the final code and on facts you have checked. Describe
  the behaviour a user sees, or the problem being fixed, before the
  implementation, and use the real names of functions, files and parameters.
- Leave out abandoned approaches, intermediate edits, tool use, the local
  commands you ran, branch or draft status and the history of the session,
  unless the reader needs them to understand the change.
- A PR description says what changed and why. Do not list the checks CI
  already runs; do mention what CI cannot show, such as a run against the live
  service or a decision about the data terms.
- Keep existing comments that are still useful; change them only when the
  change makes them wrong.
- Before finishing, reread every text you changed as someone who has none of
  the session's context.

## Code review

- Be thorough: report bugs, regressions, weak or missing tests, unclear code,
  needless complexity and departures from this guide.
- Number the findings and order them by severity. Give the file and line for
  each, and mark it blocking or non-blocking.
- Review the change, not the codebase: do not report unrelated issues that
  were there before it. Do not hold human authors to rules meant only for
  agent sessions.

## Tests

- Never hit the network. HTTP is stubbed with `responses`. Register answers
  through `tests/conftest.py` (`add`, `add_layer`, `add_query`) and read the
  queries sent with `sent`; unregistered requests fail the test.
- **Test data must be made up.** `conftest.py` builds field definitions
  with a few of the real field names (`wind_fields`) and records with
  invented plants, owners, places and numbers from simple formulas
  (`wind_record`, `square`, `query_answer`). Never store or paste real
  records in the repository, even trimmed: the package ships no data.
- CLI tests drive `dgeg_plants.cli.main([...])` with an argv list.
- `tests/conftest.py` loads `wrapkit.testing` (`pytest_plugins`); its autouse
  fixtures turn on `wrapkit_sleeps` (sleeps recorded, not slept; the
  `sleeps` fixture returns them), `wrapkit_fresh_throttles` and
  `isolated_home` (the default cache lands in a temporary folder), and reset
  the CLI's log handlers after each test. Never patch `wrapkit.http`
  internals.
- Add tests for every new behaviour; keep coverage healthy.

## Dependencies

- Add runtime deps with `uv add <pkg>`; dev/typing deps go in the `dev`/`typing`
  groups in `pyproject.toml`.
- A dependency used only at runtime by pandas (e.g. `pyarrow`) must be added to
  `[tool.deptry.per_rule_ignores] DEP002`, since it is not imported directly.

## Citation and data terms

Keep `CITATION.cff` and the README citation in step with each release (the
author e-mail is the GitHub no-reply address), and keep the README "Data and
terms" section true: the MIT License covers the code only; the layers are
DGEG's under CC BY 4.0 (from its dados.gov.pt records; credit the source,
link the licence, say what the client changed: trimmed text, typed values,
dates read as Lisbon days, the added `latitude` and `longitude`); some
records name private persons; no data is shipped in the package, and the
tests use made-up values only.

## Git and releases

- Work on a branch (`feature/…`, `fix/…`, `chore/…`), open a PR, and squash-merge
  once CI is green. Reference issues with `Closes #N`.
- **Commit as the repo owner.** Do not skip hooks or bypass signing.
- **Releasing** (SemVer): after merging to `main`,
  1. move the `[Unreleased]` changelog items under a new `## [X.Y.Z] - <date>`
     section and update the compare links at the bottom;
  2. bump the version in **`pyproject.toml`**, **`CITATION.cff`** (`version` and
     `date-released`), **`src/dgeg_plants/__init__.py`** (`__version__`), the README
     citation line, and **`uv.lock`** (`uv lock`);
  3. commit, push, wait for CI;
  4. `git tag -a vX.Y.Z` and `gh release create vX.Y.Z`.
- Releases publish to PyPI as `dgeg-plants-client`: publishing a GitHub release runs
  `.github/workflows/publish.yml` (there is no manual trigger), which checks
  that the tag, `pyproject`, `CITATION` and `__version__` agree, then builds
  with the locked `build` group. A second job, the only one that can get a
  PyPI upload token, publishes the built files through Trusted Publishing
  (needs the Trusted Publisher and the `pypi` environment). Never build or
  run repository code in that job. Release tags (`v*`) cannot be moved or
  deleted. Actions are pinned to commit SHAs; Dependabot keeps them current.
