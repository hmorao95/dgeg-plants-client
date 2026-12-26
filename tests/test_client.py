"""Tests of :class:`dgeg_plants.DgegPlantsClient` against mocked answers."""

from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pandas as pd
import polars as pl
import pytest
import responses

from dgeg_plants import (
    PAGE_SIZE,
    RATE_LIMIT,
    BlockedError,
    DgegPlantsClient,
    DgegPlantsError,
    DgegPlantsHTTPError,
    QueryError,
)
from dgeg_plants import client as client_module
from dgeg_plants.client import _centre, _days, _end_day, _names, _start_day
from tests.conftest import (
    CNG,
    DAY,
    JAN_2024,
    SOLAR,
    WIND,
    add_layer,
    add_query,
    grouped_answer,
    query_answer,
    sent,
    square,
    wind_fields,
    wind_record,
)


def test_bounds():
    """Bounds take years, days, periods and dates; ``end`` keeps a period whole."""
    assert _start_day(None) is None
    assert _end_day(None) is None
    assert _start_day("2024-Q2") == dt.date(2024, 4, 1)
    assert _start_day(2024) == dt.date(2024, 1, 1)
    assert _start_day(dt.date(2024, 5, 6)) == dt.date(2024, 5, 6)
    assert _start_day(dt.datetime(2024, 5, 6, 9, tzinfo=dt.UTC)) == dt.date(2024, 5, 6)
    assert _end_day("2024-02") == dt.date(2024, 2, 29)
    assert _end_day(2024) == dt.date(2024, 12, 31)
    assert _end_day(dt.date(2024, 5, 6)) == dt.date(2024, 5, 6)
    assert _end_day(dt.datetime(2024, 5, 6, 9, tzinfo=dt.UTC)) == dt.date(2024, 5, 6)


@pytest.mark.parametrize(
    "end", ["2024-06-15", " 2024-06-15 ", "2024-06-15T18:30", dt.date(2024, 6, 15)]
)
@responses.activate
def test_end_day_is_kept(client, end):
    """A day given as ``end`` is the last one kept, as text, with a time or as a date."""
    add_query({"count": 3})
    assert client.count("wind", start="2024-06-15", end=end) == 3
    assert sent()[0]["where"] == (
        "data_exploracao >= TIMESTAMP '2024-06-14 12:00:00' "
        "AND data_exploracao < TIMESTAMP '2024-06-15 12:00:00'"
    )


@pytest.mark.parametrize(
    "text",
    [
        "01/11/2026",
        "1-11-2026",
        " 01.11.2026 18:30",
        "01 11 2026",
        # A year of two digits could be the day, and pandas reads these as such.
        "24-06-15",
        "240615",
        "30/11/24",
        "5/6",
        # Quarters that pandas reads as February or as one day.
        "2024-T2",
        "2T2024",
        "2Q2024",
        # An unfinished date and two days, read as one day.
        "2024-",
        "2024-06-15/2024-06-20",
        # A time without a day, read as today.
        "12:30",
    ],
)
def test_day_with_two_readings(client, text):
    """Text that is not one day or period in one way only is refused, not guessed."""
    for bound in ("start", "end"):
        with pytest.raises(ValueError, match=r"one way only.*2024-06-15"):
            client.count("wind", **{bound: text})


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("30/11/2024", dt.date(2024, 11, 30)),
        ("30.11.2024 18:30", dt.date(2024, 11, 30)),
        ("11/30/2024", dt.date(2024, 11, 30)),
        ("05/05/2024", dt.date(2024, 5, 5)),
        ("2024/06/05", dt.date(2024, 6, 5)),
        ("2024-6-5", dt.date(2024, 6, 5)),
        ("20240605", dt.date(2024, 6, 5)),
        ("20240605T1830", dt.date(2024, 6, 5)),
        ("2024-06-05 18:30+02:00", dt.date(2024, 6, 5)),
        ("5 June 2024", dt.date(2024, 6, 5)),
        (pd.Timestamp("2024-06-05"), dt.date(2024, 6, 5)),
        (np.datetime64("2024-06-05", "ns"), dt.date(2024, 6, 5)),
    ],
)
def test_day_with_one_reading(text, day):
    """A day that can only be read in one way is taken, also as the last one kept."""
    assert _start_day(text) == _end_day(text) == day


@pytest.mark.parametrize("text", ["2024-Q2", "2024Q2"])
def test_quarter(text):
    """A quarter is kept whole."""
    assert _start_day(text) == dt.date(2024, 4, 1)
    assert _end_day(text) == dt.date(2024, 6, 30)


@pytest.mark.parametrize("text", ["now", "today"])
def test_end_now_keeps_today(monkeypatch, text):
    """``now`` read at two instants is one day, not a period that ends before today."""
    clock = iter(pd.date_range("2024-06-15 10:00", periods=4, freq="us"))
    monkeypatch.setattr(client_module, "period_start", lambda text: next(clock))
    monkeypatch.setattr(client_module, "period_end", lambda text: next(clock))
    assert _start_day(text) == _end_day(text) == dt.date(2024, 6, 15)


def test_helpers():
    """Field lists, stored days and outlines are read leniently."""
    assert _names(None) is None
    assert _names(" , ") is None
    assert _names("distrito, concelho") == ["distrito", "concelho"]
    assert _names(["distrito"]) == ["distrito"]
    winter, summer = JAN_2024, JAN_2024 + 180 * 86_400_000 - 3_600_000
    days = _days(pd.Series([winter, summer, None]))
    assert days.dt.strftime("%Y-%m-%d").tolist()[:2] == ["2024-01-01", "2024-06-29"]
    assert days.isna().tolist() == [False, False, True]
    assert _centre({"x": -8.5, "y": 40.25}) == (40.25, -8.5)
    assert _centre({"x": None, "y": 40}) == (None, None)
    assert _centre(square(0)) == pytest.approx((40.0, -8.0))
    assert _centre({"rings": []}) == (None, None)
    assert _centre({"paths": [[[1, 2], [3, 4]]]}) == (3.0, 2.0)
    assert _centre(None) == (None, None)


def test_rate_limit():
    """The client keeps to one request a second."""
    assert RATE_LIMIT.requests_per_second == pytest.approx(1.0)
    assert DgegPlantsClient.rate_limit is RATE_LIMIT


def test_layers_listing():
    """``layers`` lists the eight layers without a request."""
    frame = DgegPlantsClient.layers()
    assert frame.columns.tolist() == ["layer", "title", "path", "date_field"]
    assert frame["layer"].tolist()[:2] == ["wind", "solar"]
    assert len(frame) == 8


@responses.activate
def test_fields(client):
    """Fields are described once per layer; the geometry is left out."""
    add_layer()
    frame = client.fields("wind")
    client.fields("WIND")
    assert frame["field"].tolist()[:3] == ["objectid", "processo", "nome"]
    assert "shape" not in frame["field"].tolist()
    assert frame.set_index("field").loc["data_exploracao", "type"] == "Date"
    assert len(responses.calls) == 1
    assert sent("0") == [{"f": "json"}]


@responses.activate
def test_count(client):
    """``count`` sends the where clause and returns the number."""
    add_query({"count": 42})
    assert client.count("wind", {"distrito": "Viseu"}, start="2024", end="2024") == 42
    assert sent() == [
        {
            "where": (
                "distrito = 'Viseu' AND "
                "data_exploracao >= TIMESTAMP '2023-12-31 12:00:00' AND "
                "data_exploracao < TIMESTAMP '2024-12-31 12:00:00'"
            ),
            "returnCountOnly": "true",
            "f": "json",
        }
    ]


@responses.activate
def test_count_without_number(client):
    """An answer without a count is an error."""
    add_query({"features": []})
    with pytest.raises(DgegPlantsError, match="sent no count"):
        client.count("wind")


@responses.activate
def test_records_typed(client):
    """Records are typed by the field definitions; days are Lisbon days."""
    add_layer()
    add_query(query_answer([wind_record(1), wind_record(2), wind_record(3)]))
    frame = client.records("wind")
    assert frame.columns.tolist() == [
        "objectid",
        "processo",
        "nome",
        "subparque",
        "proprietario",
        "data_exploracao",
        "potencia_instaladakva",
        "distrito",
    ]
    assert frame["processo"].dtype == "Int64"
    assert frame["potencia_instaladakva"].dtype == "float64"
    assert frame["data_exploracao"].dt.strftime("%Y-%m-%d").tolist() == [
        "2024-01-02",
        "2024-01-03",
        "2024-01-04",
    ]
    assert frame["nome"].iloc[0] == "Parque Inventado 1"
    assert frame["subparque"].isna().tolist() == [True, True, False]
    query = sent()[0]
    assert query["where"] == "1=1"
    assert query["outFields"] == "*"
    assert query["returnGeometry"] == "false"
    assert query["orderByFields"] == "objectid"
    assert "outSR" not in query


@responses.activate
def test_records_missing_values(client):
    """Nulls stay missing in every type."""
    add_layer()
    record = dict.fromkeys(wind_record(1)) | {"objectid": 1}
    add_query(query_answer([record]))
    frame = client.records("wind")
    assert frame["processo"].isna().all()
    assert frame["data_exploracao"].isna().all()
    assert frame["nome"].isna().all()


@responses.activate
def test_records_positions(client):
    """``positions`` asks for WGS 84 geometry and adds the centres."""
    add_layer()
    add_query(
        query_answer([wind_record(1), wind_record(2)], geometries=[square(1), {"x": 1}])
    )
    frame = client.records("wind", positions=True)
    assert frame["latitude"].iloc[0] == pytest.approx(40.1)
    assert frame["longitude"].iloc[0] == pytest.approx(-8.1)
    assert frame["latitude"].isna().tolist() == [False, True]
    query = sent()[0]
    assert query["returnGeometry"] == "true"
    assert query["outSR"] == "4326"


@responses.activate
def test_records_pages(client, monkeypatch):
    """Records are asked for page by page until a short page."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 2)
    add_layer()
    add_query(query_answer([wind_record(1), wind_record(2)], exceeded=True))
    add_query(query_answer([wind_record(3), wind_record(4)], exceeded=True))
    add_query(query_answer([wind_record(5)]))
    frame = client.records(
        "wind", {"distrito": ["A", "B"]}, fields=["processo", "nome"]
    )
    assert frame["processo"].tolist() == [101, 102, 103, 104, 105]
    assert [q["resultOffset"] for q in sent()] == ["0", "2", "4"]
    assert {q["resultRecordCount"] for q in sent()} == {"2"}
    assert sent()[0]["outFields"] == "processo,nome,objectid"
    assert sent()[0]["where"] == "distrito IN ('A', 'B')"


@responses.activate
def test_records_server_limit_below_page(client, monkeypatch):
    """A short page flagged as exceeding the limit is not the last one."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 3)
    add_layer()
    add_query(query_answer([wind_record(1)], exceeded=True))
    add_query(query_answer([wind_record(2)]))
    assert len(client.records("wind")) == 2
    assert [q["resultOffset"] for q in sent()] == ["0", "1"]


@responses.activate
def test_records_last_page_full(client, monkeypatch):
    """A full last page, which is not flagged, is followed by an empty one."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 2)
    add_layer()
    add_query(query_answer([wind_record(1), wind_record(2)]))
    add_query(query_answer([]))
    assert len(client.records("wind")) == 2
    assert len(sent()) == 2


_READERS = {
    "records": lambda c, folder: c.records("wind"),
    "records of one field": lambda c, folder: c.records("wind", fields="nome"),
    "records with positions": lambda c, folder: c.records("wind", positions=True),
    "to_file": lambda c, folder: c.to_file(folder / "wind.csv", "wind"),
}


@pytest.mark.parametrize("flagged", [True, False])
@pytest.mark.parametrize("page", ["repeated", "empty"])
@pytest.mark.parametrize("reader", list(_READERS))
@responses.activate
def test_page_without_a_new_record(client, tmp_path, reader, page, flagged):
    """A page that brings nothing new though more is due ends in an error, at once."""
    first = [wind_record(1), wind_record(2)]
    add_layer()
    add_query(query_answer(first, exceeded=True))
    # Every later request gets this answer.
    add_query(query_answer(first if page == "repeated" else [], exceeded=flagged))
    with pytest.raises(DgegPlantsError, match="without a new record of wind after 2"):
        _READERS[reader](client, tmp_path)
    assert len(sent()) == 2
    assert not (tmp_path / "wind.csv").exists()


@responses.activate
def test_pages_with_equal_values_are_not_repeated_pages(client):
    """Records are told apart by their object id, whatever the fields asked for."""
    add_layer()
    for number, exceeded in ((1, True), (2, True), (3, False)):
        record = {"distrito": "Vila A", "objectid": number}
        fields = _fields("distrito", "objectid")
        add_query(query_answer([record], fields, exceeded=exceeded))
    frame = client.records("wind", fields="distrito")
    assert frame.to_dict("list") == {"distrito": ["Vila A"] * 3}


@responses.activate
def test_object_id_is_returned_only_when_asked_for(client):
    """The object id added to the fields is left out; one asked for is kept."""
    add_layer()
    add_query(query_answer([wind_record(1)], _fields("objectid", "nome")))
    assert client.records("wind", fields="nome").columns.tolist() == ["nome"]
    for fields in ("OBJECTID,nome", "*", None):
        assert "objectid" in client.records("wind", fields=fields)
    assert [q["outFields"] for q in sent()] == [
        "nome,objectid",
        "OBJECTID,nome",
        "*",
        "*",
    ]


@responses.activate
def test_records_too_many_pages(client, monkeypatch):
    """A server that never stops paging is cut off."""
    monkeypatch.setattr(client_module, "PAGE_SIZE", 1)
    monkeypatch.setattr(client_module, "_MAX_PAGES", 2)
    add_layer()
    add_query(query_answer([wind_record(1)]))
    add_query(query_answer([wind_record(2)], exceeded=True))
    with pytest.raises(DgegPlantsError, match="kept sending pages"):
        client.records("wind")


@responses.activate
def test_no_field_chosen(client):
    """An empty choice of fields is refused; it does not mean every field."""
    for fields in ([], "", " , ", pd.Series([], dtype=object)):
        with pytest.raises(ValueError, match="at least one field"):
            client.records("wind", fields=fields)
    assert not responses.calls


@responses.activate
def test_records_empty_without_fields(client):
    """An empty answer without field definitions takes the layer's."""
    add_layer()
    add_query({"features": []})
    frame = client.records("wind", {"distrito": "Nenhum"})
    assert frame.empty
    assert frame["processo"].dtype == "Int64"


@responses.activate
def test_layer_without_object_id(client):
    """A layer whose description names no object id is paged by ``objectid``."""
    add_layer(CNG, fields=[])
    add_query({"features": []}, url=CNG)
    assert client.records("cng_stations", fields="nome").empty
    assert sent()[0]["orderByFields"] == "objectid"


@responses.activate
def test_bounds_refused(client):
    """Bad ranges and bounds on a layer without dates fail before a request."""
    with pytest.raises(ValueError, match="is after end"):
        client.records("wind", start="2025", end="2024")
    with pytest.raises(ValueError, match="no licence dates"):
        client.count("cng_stations", start="2024")
    with pytest.raises(ValueError, match="layer must be one of"):
        client.count("fuel")
    assert not responses.calls


@responses.activate
def test_counts(client):
    """``counts`` asks for grouped counts and types them."""
    add_layer(SOLAR)
    add_query(
        {
            "features": [
                {"attributes": {"distrito": "Vila B", "records": 3}},
                {"attributes": {"distrito": None, "records": 1}},
                {"attributes": {"distrito": "Vila A", "records": 2}},
            ]
        },
        url=SOLAR,
    )
    frame = client.counts("solar", "distrito", {"tipo_central": "CS"})
    assert frame["distrito"].tolist() == ["Vila A", "Vila B", None]
    assert frame["records"].tolist() == [2, 3, 1]
    assert frame["records"].dtype == "Int64"
    query = sent()[0]
    assert query["groupByFieldsForStatistics"] == "distrito"
    assert query["where"] == "tipo_central = 'CS'"
    statistics = json.loads(query["outStatistics"])
    assert statistics == [
        {
            "statisticType": "count",
            "onStatisticField": "objectid",
            "outStatisticFieldName": "records",
        }
    ]


def _fields(*names: str) -> list[dict[str, str]]:
    """Return the made-up wind definitions of some fields, in the order given."""
    known = {f["name"]: f for f in wind_fields()}
    return [known[n] for n in names]


@responses.activate
def test_counts_field_in_capitals(client):
    """A field name in any case gives its values, under the server's own name."""
    add_layer()
    groups = [("Vila A", 7, 3), ("Vila B", 7, 1)]
    add_query(grouped_answer(_fields("distrito", "processo"), *groups))
    frame = client.counts("wind", ["Distrito", "PROCESSO"])
    assert frame.columns.tolist() == ["distrito", "processo", "records"]
    assert frame["distrito"].tolist() == ["Vila A", "Vila B"]
    assert frame["processo"].tolist() == [7, 7]
    assert sent()[0]["groupByFieldsForStatistics"] == "Distrito,PROCESSO"


@responses.activate
def test_counts_without_the_field_asked_for(client):
    """An answer without the group's field is an error, not an empty column."""
    add_layer()
    add_query(grouped_answer(_fields("distrito"), ("Vila A", 3)))
    with pytest.raises(DgegPlantsError, match="without the field nome"):
        client.counts("wind", "nome")


@responses.activate
def test_counts_cut_at_the_limit(client):
    """A grouped count that the server marks as cut is an error, not a short table."""
    add_layer()
    cut = grouped_answer(_fields("distrito"), ("Vila A", 3))
    add_query(cut | {"exceededTransferLimit": True})
    with pytest.raises(DgegPlantsError, match="only a part of the wind counts by"):
        client.counts("wind", "distrito")


@responses.activate
def test_counts_by_a_field_given_twice(client):
    """A field given twice, in whatever case, is one column."""
    add_layer()
    add_query(grouped_answer(_fields("distrito"), ("Vila A", 3)))
    frame = client.counts("wind", "distrito,DISTRITO")
    assert frame.to_dict("list") == {"distrito": ["Vila A"], "records": [3]}


@responses.activate
def test_counts_are_typed_as_records(client):
    """Group fields have the types of ``records``: days, whole numbers, trimmed text."""
    fields = ["data_exploracao", "processo", "potencia_instaladakva", "nome"]
    summer = JAN_2024 + 180 * DAY
    values = [
        # Grouped, a summer day comes as 00:00; in a record it is 23:00 the day before.
        (summer, 4, 2.5, "Parque A "),
        (-3 * DAY, None, 1.0, "Parque B"),
        (None, 6, None, ""),
    ]
    add_layer()
    add_query(grouped_answer(_fields(*fields), *((*v, 1) for v in values)))
    add_query(
        query_answer(
            [dict(zip(fields, v, strict=True)) for v in values], _fields(*fields)
        )
    )
    counted = client.counts("wind", fields)
    records = client.records("wind", fields=fields)
    assert counted[fields].dtypes.to_dict() == records.dtypes.to_dict()
    assert counted["records"].dtype == "Int64"
    assert counted.to_csv(index=False).splitlines() == [
        "data_exploracao,processo,potencia_instaladakva,nome,records",
        "1969-12-29,,1.0,Parque B,1",
        "2024-06-29,4,2.5,Parque A,1",
        ",6,,,1",
    ]


@responses.activate
def test_counts_keep_the_group_without_a_date(client):
    """The records without a date stay one group, with a missing day."""
    add_layer()
    add_query(
        grouped_answer(_fields("data_exploracao"), (JAN_2024, 19), (None, 458)),
    )
    frame = client.counts("wind", "data_exploracao")
    assert frame["data_exploracao"].tolist()[0] == pd.Timestamp("2024-01-01")
    assert frame["data_exploracao"].isna().tolist() == [False, True]
    assert frame["records"].tolist() == [19, 458]


@responses.activate
def test_counts_add_up_groups_equal_after_trimming(client):
    """Text that differs only in outer spaces is one group; so is missing text."""
    add_layer()
    groups = [("Vila A", 2), (None, 1), ("Vila A ", 3), ("Vila B", 1), (" ", 4)]
    add_query(grouped_answer(_fields("distrito"), *groups))
    frame = client.counts("wind", "distrito")
    assert frame["distrito"].tolist() == ["Vila A", "Vila B", None]
    assert frame["records"].tolist() == [5, 1, 5]


@responses.activate
def test_counts_without_groups(client):
    """A selection without records gives an empty frame with the same columns."""
    add_layer()
    add_query(grouped_answer(_fields("data_exploracao")))
    frame = client.counts("wind", "DATA_EXPLORACAO", {"distrito": "Nenhum"})
    assert frame.empty
    assert frame.columns.tolist() == ["data_exploracao", "records"]


@responses.activate
def test_missing_dates_are_not_converted(client, monkeypatch):
    """Missing dates are kept from pandas' conversion, which fails on them in 2.2."""
    convert = pd.to_datetime

    def strict(values, **options):
        assert values.notna().all()
        return convert(values, **options)

    monkeypatch.setattr(pd, "to_datetime", strict)
    add_layer()
    without = wind_record(1) | {"data_exploracao": None}
    add_query(query_answer([without, wind_record(2)]))
    add_query(query_answer([without]))
    some = client.records("wind")["data_exploracao"]
    none = client.records("wind")["data_exploracao"]
    assert some.isna().tolist() == [True, False]
    assert none.isna().tolist() == [True]
    assert some.dtype == none.dtype == "datetime64[ns]"


def test_counts_need_a_group(client):
    """``counts`` needs a field to group by."""
    with pytest.raises(ValueError, match="group by"):
        client.counts("wind", " ")


@responses.activate
def test_query_error(client):
    """ArcGIS's error object, sent with HTTP 200, becomes QueryError."""
    add_query(
        {
            "error": {
                "code": 400,
                "message": "Unable to complete operation.",
                "details": [],
            }
        }
    )
    with pytest.raises(QueryError) as info:
        client.count("wind", where="nome = ")
    assert info.value.code == 400


@responses.activate
def test_query_error_without_code(client):
    """An error object without a numeric code still raises."""
    add_query({"error": {"code": "x", "message": "Odd."}})
    with pytest.raises(QueryError) as info:
        client.count("wind")
    assert info.value.code is None


@responses.activate
def test_not_json(client):
    """A body that is not a JSON object is an error."""
    add_query("not json")
    add_query("[1, 2]")
    with pytest.raises(DgegPlantsError, match="other than JSON"):
        client.count("wind")
    with pytest.raises(DgegPlantsError, match="unexpected shape"):
        client.count("wind")


@responses.activate
def test_web_page_is_blocked(client):
    """An HTML answer is a block or an outage."""
    add_query("<html>Access denied</html>", status=403, content_type="text/html")
    with pytest.raises(BlockedError, match="web page"):
        client.count("wind")


@responses.activate
def test_error_status(client):
    """A plain error status becomes DgegPlantsHTTPError."""
    add_query('{"message": "Gone"}', status=404)
    with pytest.raises(DgegPlantsHTTPError) as info:
        client.count("wind")
    assert info.value.status_code == 404
    assert info.value.url == f"{WIND}/query"


@responses.activate
def test_error_text(client):
    """Tags are taken out of an error text, in linear time.

    A pattern that rescans the text from every "<" would take over a minute.
    """
    add_query("<b>Gone</b> &amp; away", status=404, content_type="text/plain")
    with pytest.raises(DgegPlantsHTTPError) as info:
        client.count("wind")
    assert info.value.detail == "Gone & away"
    responses.reset()
    add_query("<" * 500_000, status=404, content_type="text/plain")
    with pytest.raises(DgegPlantsHTTPError) as info:
        client.count("wind")
    assert info.value.detail == "<" * 200


@responses.activate
def test_retry_on_503(client, sleeps):
    """A 503 is retried with a wait."""
    add_query("busy", status=503, content_type="text/plain")
    add_query({"count": 1})
    assert client.count("wind") == 1
    assert sleeps


@responses.activate
def test_as_polars(client):
    """``as_polars`` returns a polars frame."""
    add_layer()
    add_query(query_answer([wind_record(1), wind_record(2)]))
    frame = client.records("wind", as_polars=True)
    assert isinstance(frame, pl.DataFrame)
    assert frame.height == 2


@responses.activate
def test_to_file(client, tmp_path):
    """``to_file`` writes the records and returns the count."""
    add_layer()
    add_query(query_answer([wind_record(1), wind_record(2)]))
    path = tmp_path / "wind.csv"
    assert client.to_file(path, "wind", {"distrito": "Viseu"}) == 2
    assert pd.read_csv(path)["processo"].tolist() == [101, 102]


@responses.activate
def test_cache(tmp_path):
    """With a cache folder, the same query is sent once."""
    add_query({"count": 7})
    for _ in range(2):
        with DgegPlantsClient(cache_dir=tmp_path) as client:
            assert client.count("wind") == 7
    assert len(sent()) == 1


_FAULT = {"error": {"code": 500, "message": "Error performing query operation"}}


@pytest.mark.parametrize("fault", [_FAULT, "", "not json", "[1, 2]"])
@responses.activate
def test_errors_are_not_cached(tmp_path, fault):
    """An error sent with HTTP 200 is not kept: the next call asks the server."""
    add_query(fault)
    add_query({"count": 5})
    with DgegPlantsClient(cache_dir=tmp_path) as client:
        with pytest.raises(DgegPlantsError):
            client.count("wind")
        assert [client.count("wind"), client.count("wind")] == [5, 5]
    assert len(sent()) == 2


@responses.activate
def test_cached_errors_are_asked_again(tmp_path, monkeypatch):
    """An error that an earlier version kept in the cache is not repeated from it."""
    add_query(_FAULT)
    add_query({"count": 5})
    with DgegPlantsClient(cache_dir=tmp_path) as client:
        # The earlier version checked an answer only after it was stored.
        with monkeypatch.context() as patch:
            patch.setattr(client, "_check", lambda resp, label: None)
            client._send(
                "GET",
                "CE/MapServer/0/query",
                params={"where": "1=1", "returnCountOnly": "true", "f": "json"},
                cache=True,
            )
        assert client.count("wind") == 5
    assert len(sent()) == 2


def test_page_size():
    """Pages stay within the smallest layer limit seen (2,000)."""
    assert PAGE_SIZE <= 2_000
    assert wind_fields()[0]["name"] == "objectid"
