from datetime import date, datetime, timezone
from decimal import Decimal
from v36.sec_xbrl import SecXbrlFact
from v36.sec_financials import select_latest_cash_balance, derive_quarterly_capex, derive_free_cash_flow
from v36.sec_periods import derive_quarterly_cash_flows

def fact(concept,value,end,start=None,accn="a",unit="USD"):
    return SecXbrlFact("123","us-gaap",concept,concept,Decimal(value),unit,start,end,"10-Q",end,accn,None,
        "https://sec.example/"+accn,datetime(2026,12,5,tzinfo=timezone.utc))

def test_cash_balance_uses_instant_fact_and_prefers_unrestricted_concept():
    rows=(fact("CashAndCashEquivalentsAtCarryingValue","100","2026-09-30"),
          fact("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents","120","2026-09-30"),
          fact("CashAndCashEquivalentsAtCarryingValue","90","2026-06-30"),
          fact("CashAndCashEquivalentsAtCarryingValue","999","2026-09-30","2026-01-01"))
    result=select_latest_cash_balance(rows)
    assert result is not None and result.value==Decimal("100")
    assert result.concept=="CashAndCashEquivalentsAtCarryingValue"

def test_cash_balance_returns_none_without_instant_fact():
    assert select_latest_cash_balance((fact("CashAndCashEquivalentsAtCarryingValue","100","2026-09-30","2026-01-01"),)) is None

def test_quarterly_capex_and_free_cash_flow_align_exact_periods():
    cfo=(fact("NetCashProvidedByUsedInOperatingActivities","-20","2026-09-30","2026-07-01","cfo"),)
    capex_facts=(fact("PaymentsToAcquirePropertyPlantAndEquipment","5","2026-09-30","2026-07-01","capex"),)
    op=derive_quarterly_cash_flows(cfo)
    capex=derive_quarterly_capex(capex_facts)
    fcf=derive_free_cash_flow(op,capex)
    assert len(fcf)==1 and fcf[0].value==Decimal("-25")
    assert set(fcf[0].accession_numbers)=={"cfo","capex"}

def test_free_cash_flow_omits_missing_or_negative_ambiguous_capex():
    op=derive_quarterly_cash_flows((fact("NetCashProvidedByUsedInOperatingActivities","-20","2026-09-30","2026-07-01"),))
    assert derive_free_cash_flow(op,())==()
    capex=derive_quarterly_capex((fact("PaymentsToAcquirePropertyPlantAndEquipment","-5","2026-09-30","2026-07-01"),))
    assert derive_free_cash_flow(op,capex)==()
