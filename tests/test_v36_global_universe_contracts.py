from datetime import datetime, timezone

import pytest

from v36.coverage import SourceCoverage
from v36.issuers import Issuer
from v36.universe import GlobalUniverseSnapshot


def coverage():
    return SourceCoverage("Registry", "US", "SUCCESS",
                          datetime(2026, 12, 5, tzinfo=timezone.utc),
                          1, 1, 0)


def test_global_universe_snapshot_accepts_consistent_typed_records():
    snapshot = GlobalUniverseSnapshot(
        (Issuer("issuer-1", "Example Bio", "US"),),
        (coverage(),), (), (),
    )
    assert snapshot.issuers[0].issuer_id == "issuer-1"


def test_global_universe_snapshot_rejects_duplicate_issuer_ids():
    issuer = Issuer("issuer-1", "Example Bio", "US")
    with pytest.raises(ValueError, match="must be unique"):
        GlobalUniverseSnapshot((issuer, issuer), (coverage(),), (), ())


def test_global_universe_snapshot_rejects_accepted_and_quarantined_overlap():
    issuer = Issuer("issuer-1", "Example Bio", "US")
    with pytest.raises(ValueError, match="also be quarantined"):
        GlobalUniverseSnapshot((issuer,), (coverage(),), ("issuer-1",), ())


def test_global_universe_snapshot_rejects_untyped_coverage_and_warnings():
    issuer = Issuer("issuer-1", "Example Bio", "US")
    with pytest.raises(TypeError, match="SourceCoverage"):
        GlobalUniverseSnapshot((issuer,), (object(),), (), ())
    with pytest.raises(TypeError, match="warnings"):
        GlobalUniverseSnapshot((issuer,), (coverage(),), (), ["bad"])



def test_global_universe_builder_rejects_malformed_batch_collections():
    from v36.universe import build_global_universe
    with pytest.raises(TypeError, match="tuple or list"):
        build_global_universe(iter(()))
    with pytest.raises(TypeError, match="AdapterBatch"):
        build_global_universe((object(),))



def test_global_universe_preserves_adapter_rejected_record_counts():
    from v36.adapters import AdapterBatch
    from v36.universe import build_global_universe

    batch = AdapterBatch(
        "Official Registry", "US",
        datetime(2026, 12, 5, tzinfo=timezone.utc),
        "https://registry.example",
        (Issuer("issuer-1", "Example Bio", "US"),),
        rejected_records=2,
    )
    result = build_global_universe((batch,))
    row = result.source_coverage[0]
    assert row.discovered_records == 3
    assert row.accepted_issuers == 1
    assert row.rejected_records == 2
    assert row.state == "PARTIAL"



def test_global_universe_rejects_duplicate_source_market_batches():
    from v36.adapters import AdapterBatch
    from v36.universe import build_global_universe
    batch = AdapterBatch(
        "Registry", "US",
        datetime(2026, 12, 5, tzinfo=timezone.utc),
        "https://registry.example", (),
    )
    with pytest.raises(ValueError, match="duplicate source/market"):
        build_global_universe((batch, batch))
