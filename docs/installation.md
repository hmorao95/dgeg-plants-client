# Installation

Requires Python 3.12 or newer.

```bash
uv add git+https://github.com/hmorao95/dgeg-plants-client
# or
pip install git+https://github.com/hmorao95/dgeg-plants-client
```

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
uv add "dgeg-plants-client[polars] @ git+https://github.com/hmorao95/dgeg-plants-client"
# or
pip install "dgeg-plants-client[polars] @ git+https://github.com/hmorao95/dgeg-plants-client"
```

`pyarrow` (Parquet export) is a regular dependency; Excel export uses
`openpyxl`, which comes with `wrapkit`.

## No API key

DGEG's map server is public: no key or other secret is
needed, for live use or for the test suite.

## Building these docs

```bash
uv run --group docs sphinx-build docs docs/_build/html
```

Then open `docs/_build/html/index.html`.
