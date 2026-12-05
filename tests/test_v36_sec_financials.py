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
          fact("CashAndCashEquivalentsAtCarryingValue","999","2026-09-30","2026-01-01"),
          fact("CashAndCashEquivalentsAtCarryingValue","500","2026-09-30",unit="shares"))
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

def test_fcf_trend_requires_contiguous_quarters_and_compares_ttm():
    from v36.sec_financials import FreeCashFlowQuarter, summarize_free_cash_flow_trend
    from datetime import timedelta
    starts=[date(2024,1,1),date(2024,4,1),date(2024,7,1),date(2024,10,1),
            date(2025,1,1),date(2025,4,1),date(2025,7,1),date(2025,10,1)]
    ends=[date(2024,3,31),date(2024,6,30),date(2024,9,30),date(2024,12,31),
          date(2025,3,31),date(2025,6,30),date(2025,9,30),date(2025,12,31)]
    rows=tuple(FreeCashFlowQuarter(Decimal("-35" if i<4 else "-20"),"USD",starts[i],ends[i],
        Decimal("-30"),Decimal("5"),("https://sec.example",),(f"a{i}",),"test") for i in range(8))
    result=summarize_free_cash_flow_trend(rows)
    assert result is not None
    assert result.trailing_twelve_months==Decimal("-80")
    assert result.prior_trailing_twelve_months==Decimal("-140")
    assert result.direction=="IMPROVING"

def test_conversion_to_financial_facts_is_not_marked_verified():
    from v36.sec_financials import to_financial_facts
    quarter=derive_quarterly_capex((fact("PaymentsToAcquirePropertyPlantAndEquipment","5","2026-09-30","2026-07-01"),))
    converted=to_financial_facts(quarter)
    assert len(converted)==1
    assert converted[0].verified is False
    assert converted[0].unit=="cash_flow"

def test_capex_ytd_values_are_differenced_into_discrete_quarters():
    q1=fact("PaymentsToAcquirePropertyPlantAndEquipment","4","2026-03-31","2026-01-01","capex-q1")
    h1=fact("PaymentsToAcquirePropertyPlantAndEquipment","13","2026-06-30","2026-01-01","capex-h1")
    quarters=derive_quarterly_capex((q1,h1))
    q2=[item for item in quarters if item.end==date(2026,6,30)]
    assert len(q2)==1 and q2[0].value==Decimal("9")
    assert set(q2[0].accession_numbers)=={"capex-q1","capex-h1"}

def test_capex_with_non_currency_units_is_not_used_for_fcf():
    op=derive_quarterly_cash_flows((fact("NetCashProvidedByUsedInOperatingActivities","-20","2026-09-30","2026-07-01"),))
    capex=derive_quarterly_capex((fact("PaymentsToAcquirePropertyPlantAndEquipment","5","2026-09-30","2026-07-01",unit="shares"),))
    assert derive_free_cash_flow(op,capex)==()
