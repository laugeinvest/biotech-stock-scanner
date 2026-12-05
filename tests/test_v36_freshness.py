from datetime import date
import pytest
from v36.freshness import assess_freshness

def test_freshness_within_source_window():
    result=assess_freshness("2026-12-01","2026-12-05",7)
    assert result.status=="FRESH"
    assert result.age_days==4

def test_stale_evidence_is_explicit():
    result=assess_freshness("2026-01-01","2026-12-05",30)
    assert result.status=="STALE"

def test_missing_date_remains_unknown():
    assert assess_freshness(None,"2026-12-05",30).status=="UNKNOWN"

def test_future_dated_evidence_is_not_treated_as_fresh():
    result=assess_freshness("2026-12-06","2026-12-05",30)
    assert result.status=="FUTURE_DATED"

def test_invalid_age_window_rejected():
    with pytest.raises(ValueError):
        assess_freshness("2026-12-01","2026-12-05",-1)
