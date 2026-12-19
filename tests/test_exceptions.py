"""Tests of the exception types."""

from __future__ import annotations

from dgeg_plants.exceptions import (
    BlockedError,
    DgegPlantsError,
    DgegPlantsHTTPError,
    QueryError,
)


def test_http_error_message():
    """The HTTP error keeps its context and formats a readable message."""
    error = DgegPlantsHTTPError(502, "https://example.org/x", "Bad gateway")
    assert error.status_code == 502
    assert error.url == "https://example.org/x"
    assert error.detail == "Bad gateway"
    assert str(error).endswith("https://example.org/x failed [502]: Bad gateway")
    assert str(DgegPlantsHTTPError(500, "u")).endswith("u failed [500]")


def test_query_error_message():
    """The query error carries the server's code, message and details."""
    error = QueryError(400, "Failed to execute query.", ["Invalid field: X"])
    assert error.code == 400
    assert error.details == ["Invalid field: X"]
    assert "[400]: Failed to execute query. (Invalid field: X)" in str(error)
    assert "(" not in str(QueryError(None, "No.", [])).split("No.")[1].split("Check")[0]


def test_hierarchy():
    """Every package error derives from DgegPlantsError."""
    for kind in (DgegPlantsHTTPError, QueryError, BlockedError):
        assert issubclass(kind, DgegPlantsError)
