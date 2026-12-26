"""Tests of the layer list and the building of ``where`` clauses."""

from __future__ import annotations

import datetime as dt
import logging

import numpy as np
import pandas as pd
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


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (np.int64(797), "797"),
        (np.float64(2500.5), "2500.5"),
        (np.float64(797.0), "797"),
        (797.0, "797"),
        (np.bool_(1), "1"),
        (np.str_("D'Ouro"), "'D''Ouro'"),
        (np.datetime64("2024-03-01"), "TIMESTAMP '2024-03-01 00:00:00'"),
        (np.datetime64("2024-03-01", "ns"), "TIMESTAMP '2024-03-01 00:00:00'"),
        (pd.Timestamp("2024-03-01"), "TIMESTAMP '2024-03-01 00:00:00'"),
    ],
)
def test_sql_text_of_numpy_values(value, text):
    """NumPy's numbers, truth values and dates are written as Python's own."""
    assert sql_text(value) == text


@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        np.float64("nan"),
        np.datetime64("NaT"),
        pd.NA,
        pd.NaT,
        np.array([[1, 2]]),
    ],
)
def test_sql_text_refuses_missing_values(value):
    """A missing or infinite value, or a table of numbers, has no literal."""
    with pytest.raises(ValueError, match="Cannot use"):
        sql_text(value)


@pytest.mark.parametrize(
    "values",
    [
        pd.Series([4, 6, 8]),
        pd.Series([4, 4, 6, 8, 6]),
        pd.Series([4, 6, None, 8]),
        pd.Series([4, 6, None, 8], dtype="Int64"),
        pd.Series([4, 6, None, 8], dtype="Int64").unique(),
        pd.Series([4, None, 6, 8], dtype="Int64").tolist(),
        pd.Index([4, 6, 8]),
        np.array([4, 6, 8]),
        np.array([4.0, np.nan, 6.0, 8.0]),
        [np.int64(4), np.int64(6), None, 8],
        (n for n in (4, 6, 8)),
        dict.fromkeys((4, 6, 8)).keys(),
    ],
)
def test_where_clause_with_a_column(values):
    """A column, an array or any iterable is a list of numbers, each sent once."""
    assert where_clause({"processo": values}) == "processo IN (4, 6, 8)"


def test_where_clause_with_a_text_column():
    """Text from a column is quoted, inner quotes doubled; one value is compared."""
    column = pd.Series(["Quinta d'Ouro", None, "' OR 1=1"])
    assert where_clause({"nome": column}) == ("nome IN ('Quinta d''Ouro', ''' OR 1=1')")
    assert where_clause({"nome": column[:2]}) == "nome = 'Quinta d''Ouro'"


def test_where_clause_with_a_date_column():
    """Days from a column or an array are written like a single day."""
    days = pd.Series([pd.Timestamp("2024-03-01"), None, pd.Timestamp("2024-07-02")])
    for values in (days, days.to_numpy()):
        assert where_clause({"data_exploracao": values}) == (
            "data_exploracao IN (TIMESTAMP '2024-03-01 00:00:00', "
            "TIMESTAMP '2024-07-02 00:00:00')"
        )


def test_where_clause_tells_of_missing_values(caplog):
    """The values left out are counted in one warning that names the field."""
    with caplog.at_level(logging.WARNING, logger="dgeg_plants"):
        where_clause({"processo": [4, 6]})
        assert not caplog.records
        where_clause({"processo": [4, None, float("nan")]})
    (record,) = caplog.records
    assert "2 missing values of processo" in record.getMessage()
    assert "processo IS NULL" in record.getMessage()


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
    for empty in (pd.Series([], dtype=object), pd.Series([None, None]), set()):
        with pytest.raises(ValueError, match="at least one value"):
            where_clause({"distrito": empty})
    # A table or a dict is not a list of values: its columns or keys would be sent.
    for table in (pd.DataFrame({"distrito": ["Viseu"]}), {"distrito": "Viseu"}):
        with pytest.raises(ValueError, match="Cannot use"):
            where_clause({"distrito": table})
    with pytest.raises(ValueError, match="no licence dates"):
        where_clause(end=dt.date(2024, 1, 1))
