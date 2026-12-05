from datetime import datetime, timezone
from decimal import Decimal
from v36.sec_xbrl import SecXbrlFact
from v36.sec_metrics import select_metric_candidates

def fact(concept,end="2026-09-30",taxonomy="us-gaap",unit="USD",start=None,form="10-Q"):
    return SecXbrlFact("0000000123",taxonomy,concept,concept,Decimal("100"),unit,start,end,form,
        "2026-11-01","0001-26-000001",None,"https://data.sec.gov/example",
        datetime(2026,12,5,tzinfo=timezone.utc))

def test_cash_candidate_keeps_warning_about_restricted_cash():
    rows=select_metric_candidates((fact("CashAndCashEquivalentsAtCarryingValue"),),"cash")
    assert len(rows)==1
    assert "restricted-cash" in rows[0].interpretation_warning

def test_operating_cash_flow_candidate_warns_about_ytd_interim_periods():
    rows=select_metric_candidates((fact("NetCashProvidedByUsedInOperatingActivities",start="2026-01-01"),),"operating_cash_flow")
    assert len(rows)==1
    assert "year-to-date" in rows[0].interpretation_warning

def test_unknown_taxonomy_or_concept_not_selected():
    rows=select_metric_candidates((fact("CashAndCashEquivalentsAtCarryingValue",taxonomy="ifrs-full"),),"cash")
    assert rows==()

def test_unknown_metric_rejected():
    import pytest
    with pytest.raises(ValueError): select_metric_candidates((),"runway")

def test_instant_debt_and_share_candidates_exclude_duration_facts():
    from v36.sec_metrics import select_instant_candidates
    debt=fact("LongTermDebtNoncurrent")
    shares=SecXbrlFact("0000000123","us-gaap","EntityCommonStockSharesOutstanding","Shares",Decimal("100"),"shares",None,"2026-09-30","10-Q","2026-11-01","0001-26-000001",None,"https://data.sec.gov/example",datetime(2026,12,5,tzinfo=timezone.utc))
    duration=SecXbrlFact("0000000123","us-gaap","LongTermDebtNoncurrent","Debt",Decimal("100"),
        "USD","2026-01-01","2026-09-30","10-Q","2026-11-01","acc",None,
        "https://data.sec.gov/example",datetime(2026,12,5,tzinfo=timezone.utc))
    assert len(select_instant_candidates((debt,duration),"debt"))==1
    assert len(select_instant_candidates((shares,),"shares"))==1

def test_instant_selector_rejects_unknown_metric():
    import pytest
    from v36.sec_metrics import select_instant_candidates
    with pytest.raises(ValueError):
        select_instant_candidates((),"cash")
