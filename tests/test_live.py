"""Live smoke test against DGEG's map server (deselected; ``pytest -m live``)."""

from __future__ import annotations

import pytest

from dgeg_plants import DgegPlantsClient

pytestmark = pytest.mark.live


def test_live_counts_and_records():
    """Counts, grouped counts and records agree (four requests)."""
    with DgegPlantsClient() as client:
        total = client.count("hydro")
        by_type = client.counts("hydro", "subtipo_instalacao")
        records = client.records(
            "hydro", fields="processo,nome,data_exploracao", positions=True
        )
    assert total > 100
    assert int(by_type["records"].sum()) == total
    assert len(records) == total
    assert records["processo"].dtype == "Int64"
    assert records["latitude"].between(36, 43).mean() > 0.9
