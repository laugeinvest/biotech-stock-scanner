from datetime import datetime, timezone

import pytest

from v36.coverage import MarketCoverage, SourceCoverage


def source(market="US"):
    return SourceCoverage("Registry", market, "SUCCESS",
                          datetime(2026, 12, 5, tzinfo=timezone.utc),
                          1, 1, 0)


def test_market_coverage_accepts_typed_same_market_sources():
    coverage = MarketCoverage("US", (source(),))
    assert coverage.successful_sources == 1


def test_market_coverage_rejects_mixed_market_sources():
    with pytest.raises(ValueError, match="mix different markets"):
        MarketCoverage("US", (source("US"), source("JP")))


def test_market_coverage_rejects_untyped_or_mutable_source_collections():
    with pytest.raises(TypeError, match="tuple of SourceCoverage"):
        MarketCoverage("US", [source()])
    with pytest.raises(TypeError, match="tuple of SourceCoverage"):
        MarketCoverage("US", (object(),))



@pytest.mark.parametrize("warnings", [["mutable warning"], (object(),)])
def test_source_coverage_rejects_non_tuple_or_untyped_warnings(warnings):
    with pytest.raises(TypeError, match="tuple of strings"):
        SourceCoverage("Registry", "US", "SUCCESS", None, 0, 0, 0,
                       warnings=warnings)


def test_source_coverage_rejects_non_datetime_retrieval_timestamp():
    with pytest.raises(ValueError, match="timezone-aware datetime"):
        SourceCoverage("Registry", "US", "SUCCESS", "2026-12-05",
                       0, 0, 0)



@pytest.mark.parametrize("state", [None, [], "UNKNOWN"])
def test_source_coverage_rejects_invalid_state_values(state):
    with pytest.raises(ValueError, match="invalid source coverage state"):
        SourceCoverage("Registry", "US", state, None, 0, 0, 0)



def test_source_coverage_state_must_match_rejected_record_counts():
    with pytest.raises(ValueError, match="must be PARTIAL"):
        SourceCoverage("Registry", "US", "SUCCESS", datetime(2026, 12, 5, tzinfo=timezone.utc), 3, 1, 2)
    with pytest.raises(ValueError, match="unattempted sources"):
        SourceCoverage("Registry", "US", "NOT_RUN", datetime(2026, 12, 5, tzinfo=timezone.utc), 1, 0, 0)
