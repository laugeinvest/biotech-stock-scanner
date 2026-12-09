from datetime import datetime,timezone,date
from decimal import Decimal
from v36.esef_metrics import EsefMetricCandidate,EsefPeriod
from v36.esef_resolution import resolve_latest_esef_metric

def candidate(value=Decimal("10"),unit="iso4217:EUR",end=date(2025,12,31),url="https://example.com/a"):
    return EsefMetricCandidate("cash","ifrs-full:CashAndCashEquivalents",value,unit,
        EsefPeriod("c",None,end,True),url,datetime(2026,1,1,tzinfo=timezone.utc),"-3","review")

def test_resolves_latest_equal_candidates_without_double_counting():
    result=resolve_latest_esef_metric((candidate(),candidate(url="https://example.com/b")),"cash")
    assert result.status=="CANDIDATE" and result.value==Decimal("10")
    assert len(result.source_urls)==2

def test_conflicting_latest_values_are_ambiguous():
    result=resolve_latest_esef_metric((candidate(),candidate(Decimal("11"))),"cash")
    assert result.status=="AMBIGUOUS_VALUE" and result.value is None

def test_mixed_currency_units_are_incomparable():
    result=resolve_latest_esef_metric((candidate(),candidate(unit="iso4217:USD")),"cash")
    assert result.status=="INCOMPARABLE_UNIT"

def test_no_candidate_is_explicitly_missing():
    assert resolve_latest_esef_metric((),"cash").status=="MISSING"
