# Installation

Requires Python 3.12 or newer.

```bash
uv add dgeg-plants-client
# or
pip install dgeg-plants-client
```

The development version installs from GitHub:
`pip install git+https://github.com/hmorao95/dgeg-plants-client`.

To work on the package itself, clone it and let uv create the environment:

```bash
git clone https://github.com/hmorao95/dgeg-plants-client.git
cd dgeg-plants-client
uv sync
uv run dgeg-plants layers
```

## Optional extras

`as_polars=True` needs [polars](https://pola.rs/), an optional extra:

```bash
uv add "dgeg-plants-client[polars]"
# or
pip install "dgeg-plants-client[polars]"
```

`pyarrow` (Parquet export) is a regular dependency; Excel export uses
`openpyxl`, which comes with `wrapkit`.

## No API key

DGEG's map server is public: no key or other secret is
needed, for live use or for the test suite.

## Building these docs

The docs build needs Python 3.13 or newer; uv fetches it if needed:

```bash
uv run --isolated --python 3.13 --group docs sphinx-build docs docs/_build/html
```

Then open `docs/_build/html/index.html`.
