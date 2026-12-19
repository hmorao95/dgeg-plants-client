"""Quickstart: DGEG's registries of power plants (calls the server).

Run with ``uv run python examples/quickstart.py``. It sends five requests.
"""

from __future__ import annotations

from dgeg_plants import DgegPlantsClient


def main() -> None:
    """Print a few counts and records."""
    print(DgegPlantsClient.layers())
    with DgegPlantsClient() as client:
        print(client.count("wind", start="2020"))
        print(client.counts("solar", ["distrito", "tipo_central"]))
        hydro = client.records(
            "hydro",
            fields=["processo", "nome", "subtipo_instalacao", "data_exploracao"],
        )
        print(hydro.groupby(hydro["data_exploracao"].dt.year)["processo"].count())


if __name__ == "__main__":
    main()
