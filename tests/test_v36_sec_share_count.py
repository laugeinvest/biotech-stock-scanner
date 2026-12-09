from datetime import datetime, timezone
from decimal import Decimal
from v36.sec_xbrl import SecXbrlFact
from v36.sec_metrics import MetricCandidate
from v36.sec_share_count import reconcile_share_count

def candidate(value,concept="EntityCommonStockSharesOutstanding",end="2026-09-30",filed="2026-11-01",unit="shares",acc="a"):
    fact=SecXbrlFact("0000000123","us-gaap",concept,concept,Decimal(value),unit,None,end,
        "10-Q",filed,acc,None,"https://sec.example/"+acc,datetime(2026,12,5,tzinfo=timezone.utc))
    return MetricCandidate("shares",fact,"review")

def test_latest_common_share_count_is_retained_as_candidate_not_fully_diluted_total():
    result=reconcile_share_count((candidate("1000000"),))
    assert result.shares==1000000
    assert result.status=="CANDIDATE"

def test_multiple_share_concepts_are_not_added():
    result=reconcile_share_count((candidate("1000000"),candidate("2000","PreferredStockSharesOutstanding")))
    assert result.shares is None
    assert result.status=="AMBIGUOUS"

def test_conflicting_latest_filed_values_are_ambiguous():
    result=reconcile_share_count((candidate("1000000",acc="a"),candidate("1100000",acc="b")))
    assert result.shares is None
    assert result.status=="AMBIGUOUS"

def test_same_value_latest_filed_duplicates_are_preserved_with_both_sources():
    result=reconcile_share_count((candidate("1000000",acc="a"),candidate("1000000",acc="b")))
    assert result.shares==1000000
    assert len(result.accession_numbers)==2
