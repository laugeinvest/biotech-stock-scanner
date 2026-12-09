from datetime import datetime, timezone
import pytest
from v36.coverage import SourceCoverage,MarketCoverage

def test_unknown_expected_universe_does_not_invent_coverage_percentage():
    source=SourceCoverage("EDINET","JP","PARTIAL",datetime(2026,12,5,tzinfo=timezone.utc),100,80,20)
    assert source.coverage_ratio is None
    assert MarketCoverage("JP",(source,)).coverage_ratio is None

def test_known_coverage_denominator_calculates_ratio():
    source=SourceCoverage("SEC","US","PARTIAL",datetime(2026,12,5,tzinfo=timezone.utc),100,80,20,100)
    assert source.coverage_ratio==.8

def test_market_summary_only_averages_known_ratios():
    a=SourceCoverage("SEC","US","PARTIAL",None,100,80,20,100)
    b=SourceCoverage("other","US","PARTIAL",None,20,10,10)
    result=MarketCoverage("US",(a,b))
    assert result.coverage_ratio==.8
    assert result.successful_sources==0  # PARTIAL sources are not successful

def test_non_success_source_cannot_claim_accepted_issuers():
    with pytest.raises(ValueError):
        SourceCoverage("EDINET","JP","FAILED",None,100,10,90)

def test_rejects_naive_retrieval_timestamp():
    with pytest.raises(ValueError):
        SourceCoverage("SEC","US","SUCCESS",datetime(2026,12,5),10,10,0)


def test_overlapping_known_source_ratios_are_not_averaged():
    a=SourceCoverage("exchange-directory","AU","PARTIAL",None,100,80,20,100)
    b=SourceCoverage("regulator","AU","PARTIAL",None,100,90,10,100)
    assert MarketCoverage("AU",(a,b)).coverage_ratio is None

def test_market_coverage_rejects_mixed_market_sources():
    a=SourceCoverage("SEC","US","SUCCESS",None,10,10,0)
    b=SourceCoverage("EDINET","JP","SUCCESS",None,10,10,0)
    with pytest.raises(ValueError):
        MarketCoverage("US",(a,b))

def test_accepted_and_rejected_counts_cannot_exceed_discovered():
    with pytest.raises(ValueError):
        SourceCoverage("SEC","US","SUCCESS",None,10,8,3)
