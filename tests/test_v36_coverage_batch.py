from datetime import datetime, timezone

import pytest

from v36.coverage import SourceCoverage
from v36.store import V36Store


NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)


def coverage(name="SEC EDGAR", market="US"):
    return SourceCoverage(name, market, "SUCCESS", NOW, 10, 10, 0)


def test_coverage_batch_persists_multiple_rows_atomically(tmp_path):
    store = V36Store(tmp_path / "coverage.sqlite")
    try:
        assert store.save_coverages((coverage(), coverage("EDINET", "JP"))) == 2
        assert len(store.source_coverage_rows()) == 2
    finally:
        store.close()


def test_coverage_batch_rejects_duplicate_identity_before_write(tmp_path):
    store = V36Store(tmp_path / "coverage-duplicates.sqlite")
    row = coverage()
    try:
        with pytest.raises(ValueError, match="duplicate record identities"):
            store.save_coverages((row, row))
        assert store.source_coverage_rows() == []
    finally:
        store.close()


def test_coverage_batch_rejects_untyped_rows_before_write(tmp_path):
    store = V36Store(tmp_path / "coverage-types.sqlite")
    try:
        with pytest.raises(TypeError, match="SourceCoverage"):
            store.save_coverages((coverage(), object()))
        assert store.source_coverage_rows() == []
    finally:
        store.close()


def test_single_coverage_save_uses_batch_transaction(tmp_path):
    store = V36Store(tmp_path / "coverage-single.sqlite")
    try:
        store.save_coverage(coverage())
        assert len(store.source_coverage_rows()) == 1
    finally:
        store.close()



def test_load_source_coverage_filters_by_market_and_point_in_time(tmp_path):
    store = V36Store(tmp_path / "coverage-history.sqlite")
    try:
        store.save_coverages((
            coverage("SEC EDGAR", "US"),
            SourceCoverage(
                "EDINET", "JP", "SUCCESS",
                datetime(2026, 12, 6, 12, tzinfo=timezone.utc),
                10, 10, 0,
            ),
        ))
        rows = store.load_source_coverage(("US", "JP"), "2026-12-05")
        assert [(row.source_name, row.market) for row in rows] == [
            ("SEC EDGAR", "US")
        ]
    finally:
        store.close()


def test_load_source_coverage_rejects_invalid_market_collection(tmp_path):
    store = V36Store(tmp_path / "coverage-market-inputs.sqlite")
    try:
        with pytest.raises(TypeError, match="markets"):
            store.load_source_coverage("US", "2026-12-05")
    finally:
        store.close()
