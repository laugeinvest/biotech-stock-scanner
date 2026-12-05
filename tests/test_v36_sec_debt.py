from datetime import datetime, timezone
from decimal import Decimal
from v36.sec_xbrl import SecXbrlFact
from v36.sec_metrics import MetricCandidate
from v36.sec_debt import reconcile_debt_position

def candidate(concept,value,unit="USD",end="2026-09-30",accession="a"):
    fact=SecXbrlFact("0000000123","us-gaap",concept,concept,Decimal(value),unit,None,end,
        "10-Q",end,accession,None,"https://sec.example/"+accession,datetime(2026,12,5,tzinfo=timezone.utc))
    return MetricCandidate("debt",fact,"review")

def test_same_date_current_and_noncurrent_debt_are_reconciled():
    result=reconcile_debt_position((candidate("LongTermDebtCurrent","10"),
        candidate("LongTermDebtNoncurrent","90",accession="b")))
    assert result.total==Decimal("100")
    assert result.status=="RECONCILED"

def test_total_tag_and_component_pair_are_not_double_counted():
    result=reconcile_debt_position((candidate("LongTermDebt","100"),
        candidate("LongTermDebtCurrent","10"),candidate("LongTermDebtNoncurrent","90")))
    assert result.total is None
    assert result.status=="AMBIGUOUS"

def test_debt_currency_mismatch_prevents_reconciliation():
    result=reconcile_debt_position((candidate("LongTermDebtCurrent","10"),
        candidate("LongTermDebtNoncurrent","90","EUR")))
    assert result.total is None
    assert result.status=="INCOMPARABLE"

def test_partial_debt_components_are_not_assumed_to_be_total_debt():
    result=reconcile_debt_position((candidate("LongTermDebtNoncurrent","90"),))
    assert result.total is None
    assert result.status=="PARTIAL"
