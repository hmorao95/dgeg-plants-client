"""Tests of the layer list and the building of ``where`` clauses."""

from __future__ import annotations

import datetime as dt

import pytest

from dgeg_plants.layers import LAYERS, layer_of, sql_text, where_clause


def test_layers():
    """Eight layers; the power plants select on the operating licence date."""
    assert len(LAYERS) == 8
    assert "fuel_stations" not in LAYERS
    assert layer_of(" Wind ").path == "CE/MapServer/0"
    assert layer_of("solar").date_field == "data_exploracao"
    assert layer_of("cng_stations").date_field is None
    with pytest.raises(ValueError, match="layer must be one of"):
        layer_of("coal")


def test_sql_text():
    """Values become SQL literals; quotes are doubled."""
    assert sql_text("D'Ouro") == "'D''Ouro'"
    assert sql_text(5) == "5"
    assert sql_text(2.5) == "2.5"
    assert sql_text(value=True) == "1"
    assert sql_text(value=False) == "0"
    assert sql_text(dt.date(2024, 3, 1)) == "DATE '2024-03-01'"
    assert (
        sql_text(dt.datetime(2024, 3, 1, 12, tzinfo=dt.UTC))
        == "TIMESTAMP '2024-03-01 12:00:00'"
    )
    with pytest.raises(ValueError, match="Cannot use"):
        sql_text(None)


def test_where_clause():
    """Filters, bounds and the caller's own SQL are joined with AND."""
    assert where_clause() == "1=1"
    clause = where_clause(
        {"distrito": ["Viseu", "Guarda"], "processo": [7]},
        date_field="data_exploracao",
        start=dt.date(2024, 1, 1),
        end=dt.date(2024, 12, 31),
        where=" potencia_instaladakva > 10 ",
    )
    assert clause == (
        "distrito IN ('Viseu', 'Guarda') AND processo = 7 AND "
        "data_exploracao >= TIMESTAMP '2023-12-31 12:00:00' AND "
        "data_exploracao < TIMESTAMP '2024-12-31 12:00:00' AND "
        "(potencia_instaladakva > 10)"
    )


def test_where_clause_errors():
    """Bad filters and bounds on a layer without dates are refused."""
    with pytest.raises(ValueError, match="field names"):
        where_clause({"nome; DROP": "x"})
    with pytest.raises(ValueError, match="at least one value"):
        where_clause({"distrito": []})
    with pytest.raises(ValueError, match="no licence dates"):
        where_clause(end=dt.date(2024, 1, 1))
