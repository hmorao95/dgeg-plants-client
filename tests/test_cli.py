"""Tests of the ``dgeg-plants`` command line, driven through ``main(argv)``."""

from __future__ import annotations

import sys

import pytest
import responses

from dgeg_plants import cli as cli_module
from dgeg_plants.cli import _filters, main
from tests.conftest import (
    JAN_2024,
    SOLAR,
    add_layer,
    add_query,
    grouped_answer,
    query_answer,
    sent,
    square,
    wind_fields,
    wind_record,
)


def test_filters_parsing():
    """--filters takes a dict or ``field=a|b;other=c`` text."""
    assert _filters(None) is None
    assert _filters("  ") is None
    assert _filters({"distrito": "Viseu"}) == {"distrito": "Viseu"}
    assert _filters("distrito=Viseu|Guarda; tipo_central=CS;") == {
        "distrito": ["Viseu", "Guarda"],
        "tipo_central": "CS",
    }
    with pytest.raises(ValueError, match="must look like"):
        _filters("distrito")


@pytest.mark.parametrize(
    "filters",
    [
        "distrito=Viseu;distrito=Guarda",
        "distrito=Viseu; DISTRITO =Guarda",
        "distrito=Viseu;distrito=Viseu",
    ],
)
def test_field_given_twice(filters):
    """A field given twice is refused: only its last value would be used."""
    with pytest.raises(ValueError, match=r"twice.*=a\|b"):
        _filters(filters)


def test_layers():
    """``layers`` prints the layer list without a request."""
    out = main(["layers"])
    assert out.startswith("layer,title,path,date_field\nwind,")


@responses.activate
def test_fields():
    """``fields`` prints the field descriptions as CSV."""
    add_layer()
    out = main(["fields", "wind"])
    assert out.startswith("field,type,label\nobjectid,OID,")


@responses.activate
def test_count():
    """``count`` prints the number; bounds stay text."""
    add_query({"count": 5})
    assert main(["count", "wind", "--filters", "distrito=X", "--start", "2024"]) == 5
    assert "TIMESTAMP '2023-12-31 12:00:00'" in sent()[0]["where"]


@pytest.mark.parametrize(
    ("filters", "where"),
    [
        ("processo=4", "processo = 4"),
        ("PROCESSO=4|6", "PROCESSO IN (4, 6)"),
        ("potencia_instaladakva=2.5", "potencia_instaladakva = 2.5"),
        ("subparque=0801;processo=4", "subparque = '0801' AND processo = 4"),
        ("processo=four", "processo = 'four'"),
    ],
)
@responses.activate
def test_number_filters(filters, where):
    """Number fields get numbers; digits in a text field stay quoted text."""
    add_layer()
    add_query({"count": 5})
    assert main(["count", "wind", "--filters", filters]) == 5
    assert sent()[0]["where"] == where


@responses.activate
def test_text_filters_send_one_request():
    """The fields are read only for a filter value written as a number."""
    add_query({"count": 5})
    main(["count", "wind", "--filters", "subparque=Vila"])
    assert len(responses.calls) == 1


@responses.activate
def test_counts():
    """``counts`` groups on the server."""
    add_query(
        {"features": [{"attributes": {"distrito": "X", "records": 4}}]}, url=SOLAR
    )
    add_layer(SOLAR)
    out = main(["counts", "solar", "distrito"])
    assert out == "distrito,records\nX,4"


@responses.activate
def test_counts_in_capitals_by_date():
    """Days are printed as days, also for a field name typed in capitals."""
    add_layer()
    fields = [f for f in wind_fields() if f["name"] == "data_exploracao"]
    add_query(grouped_answer(fields, (JAN_2024, 19), (None, 458)))
    out = main(["counts", "wind", "Data_Exploracao"])
    assert out.splitlines() == ["data_exploracao,records", "2024-01-01,19", ",458"]


@responses.activate
def test_no_empty_line_after_the_csv(capsys):
    """The printed CSV ends with one line end, so a redirected file has no empty row."""
    add_layer()
    add_query({"features": [{"attributes": {"distrito": "X", "records": 4}}]})
    add_query(query_answer([wind_record(1)]))
    commands = (["layers"], ["fields", "wind"], ["counts", "wind", "distrito"])
    for command in (*commands, ["records", "wind"]):
        main(command)
        out = capsys.readouterr().out
        assert out.endswith("\n")
        assert not out.endswith("\n\n")


@responses.activate
def test_records():
    """``records`` prints the records as CSV, days without a time."""
    add_layer()
    add_query(query_answer([wind_record(1)], geometries=[square(1)]))
    out = main(
        ["records", "wind", "--positions", "--where", "potencia_instaladakva > 1"]
    )
    header, row = out.splitlines()
    assert header.startswith("objectid,processo")
    assert header.endswith(",longitude")
    assert ",2024-01-02," in row
    assert sent()[0]["where"] == "(potencia_instaladakva > 1)"
    assert sent()[0]["returnGeometry"] == "true"


@responses.activate
def test_to_file(tmp_path):
    """``to-file`` writes the file and reports the records."""
    add_layer()
    add_query(query_answer([wind_record(1), wind_record(2)]))
    path = tmp_path / "wind.csv"
    out = main(["to-file", str(path), "wind", "--end", "2024"])
    assert out == f"Wrote 2 records to {path}"
    assert path.read_text("utf-8").startswith("objectid,processo")


@responses.activate
def test_unknown_option_writes_no_file(tmp_path, capsys):
    """A misspelt option is refused before the records are fetched and written."""
    path = str(tmp_path / "wind.csv")
    for words in (
        ["to-file", path, "wind", "--strat", "2024", "--log-level", "info"],
        ["--strat=2024", "to_file", path, "wind"],
        ["to-file", path, "wind", "-strat", "2024"],
        ["to-file", path, "wind", "-x", "2024"],
    ):
        with pytest.raises(SystemExit, match=r"^Error: to-file has no option --?(s|x)"):
            main(words)
    assert not list(tmp_path.glob("*.csv"))
    assert not responses.calls


@pytest.mark.parametrize("words", [[], ["wind.csv"], ["wind.csv", "wind"]])
@pytest.mark.parametrize("asked", ["--help", "-h"])
@responses.activate
def test_help_of_to_file_writes_no_file(tmp_path, monkeypatch, capsys, words, asked):
    """``--help`` shows the command's help wherever it stands, and nothing is written."""
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as info:
        main(["to-file", *words, asked])
    assert info.value.code == 0
    assert "-e, --end=END" in capsys.readouterr().err
    assert not list(tmp_path.glob("*.csv"))
    assert not responses.calls


@pytest.mark.parametrize(
    ("words", "where", "geometry"),
    [
        (["-e", "2023"], "data_exploracao < TIMESTAMP '2023-12-31 12:00:00'", "false"),
        (
            ["-s=2024", "-p"],
            "data_exploracao >= TIMESTAMP '2023-12-31 12:00:00'",
            "true",
        ),
        (["-w", "processo > 1", "--nopositions"], "(processo > 1)", "false"),
        (["--no-cache", "--where", "a = -4"], "(a = -4)", "false"),
        (["-r", "1", "--positions", "--", "--verbose"], "1=1", "true"),
    ],
)
@responses.activate
def test_short_options_of_to_file(tmp_path, words, where, geometry):
    """The options that Fire's help lists, short forms included, are not refused."""
    add_layer()
    add_query(query_answer([wind_record(1)]))
    main(["to-file", str(tmp_path / "wind.csv"), "wind", *words])
    assert (sent()[0]["where"], sent()[0]["returnGeometry"]) == (where, geometry)
    assert (tmp_path / "wind.csv").exists()


@responses.activate
def test_cache_flags(tmp_path):
    """--cache-dir caches answers; --no-cache turns it off again."""
    add_query({"count": 1})
    main(["--cache-dir", str(tmp_path), "count", "wind"])
    main(["--cache-dir", str(tmp_path), "count", "wind"])
    assert len(sent()) == 1
    main(["--cache-dir", str(tmp_path), "--no-cache", "count", "wind"])
    assert len(sent()) == 2


@responses.activate
def test_query_error_exits_1(capsys):
    """An expected error prints a message and exits 1."""
    add_query({"error": {"code": 400, "message": "Unable to complete operation."}})
    with pytest.raises(SystemExit) as info:
        main(["count", "wind", "--where", "nome ="])
    assert info.value.code == 1
    assert "refused the query" in capsys.readouterr().err


def test_bad_layer_exits_1(capsys):
    """An unknown layer is refused."""
    with pytest.raises(SystemExit) as info:
        main(["count", "coal"])
    assert info.value.code == 1
    assert "layer must be one of" in capsys.readouterr().err


@responses.activate
def test_cli_entry_point(monkeypatch, capsys):
    """The console script prints the output once and returns None."""
    add_layer()
    monkeypatch.setattr(sys, "argv", ["dgeg-plants", "fields", "wind"])
    assert cli_module.cli() is None
    assert capsys.readouterr().out.startswith("field,type")
