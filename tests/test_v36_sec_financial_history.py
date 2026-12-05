from datetime import datetime, timezone
from decimal import Decimal
import pytest
from v36.sec_xbrl import SecXbrlFact
from v36.sec_financial_history import build_sec_financial_history

def fact(concept,value,end,start=None,accn="a",unit="USD",cik="0000000123"):
    return SecXbrlFact(cik,"us-gaap",concept,concept,Decimal(value),unit,start,end,"10-Q",end,accn,None,
        "https://sec.example/"+accn,datetime(2026,12,5,tzinfo=timezone.utc))

def test_builds_partial_history_and_keeps_missing_financials_explicit():
    result=build_sec_financial_history((fact("CashAndCashEquivalentsAtCarryingValue","100","2026-09-30"),))
    assert result.cik=="0000000123"
    assert result.cash_balance is not None
    assert result.operating_cash_flow_quarters==()
    assert result.free_cash_flow_quarters==()
    assert result.coverage=="PARTIAL"
    assert any("Free cash flow unavailable" in item for item in result.warnings)

def test_builds_aligned_operating_cash_flow_and_fcf_quarter():
    rows=(fact("NetCashProvidedByUsedInOperatingActivities","-20","2026-09-30","2026-07-01","cfo"),
          fact("PaymentsToAcquirePropertyPlantAndEquipment","5","2026-09-30","2026-07-01","capex"),
          fact("EntityCommonStockSharesOutstanding","1000000","2026-09-30",None,"shares","shares"))
    result=build_sec_financial_history(rows)
    assert len(result.operating_cash_flow_quarters)==1
    assert len(result.free_cash_flow_quarters)==1
    assert result.free_cash_flow_quarters[0].value==Decimal("-25")
    assert len(result.share_count_candidates)==1

def test_refuses_to_mix_ciks_in_one_profile():
    rows=(fact("CashAndCashEquivalentsAtCarryingValue","100","2026-09-30",cik="1"),
          fact("CashAndCashEquivalentsAtCarryingValue","200","2026-09-30",cik="2"))
    with pytest.raises(ValueError):
        build_sec_financial_history(rows)

def test_profile_uses_latest_period_debt_and_share_count_candidates():
    rows=(fact("LongTermDebtNoncurrent","100","2025-12-31",None,"debt-old"),
          fact("LongTermDebtNoncurrent","80","2026-09-30",None,"debt-new"),
          fact("EntityCommonStockSharesOutstanding","900000","2025-12-31",None,"shares-old","shares"),
          fact("EntityCommonStockSharesOutstanding","1000000","2026-09-30",None,"shares-new","shares"))
    result=build_sec_financial_history(rows)
    assert len(result.debt_candidates)==1
    assert result.debt_candidates[0].fact.value==Decimal("80")
    assert len(result.share_count_candidates)==1
    assert result.share_count_candidates[0].fact.value==Decimal("1000000")

def test_financial_history_quality_flags_stale_cash_and_unsupported_currency():
    from dataclasses import replace
    from v36.sec_financial_history import financial_history_quality_checks
    base=build_sec_financial_history((
        fact("CashAndCashEquivalentsAtCarryingValue","100","2026-03-31",None,"cash",unit="XXX"),
        fact("NetCashProvidedByUsedInOperatingActivities","-20","2026-09-30","2026-07-01","cfo"),
    ))
    flags=financial_history_quality_checks(base)
    assert "CASH_BALANCE_OLDER_THAN_LATEST_CASH_FLOW" in flags
    assert "CASH_CURRENCY_NOT_SUPPORTED_FOR_RUNWAY" in flags

def test_quality_checks_are_empty_for_minimal_noncontradictory_history():
    from v36.sec_financial_history import financial_history_quality_checks
    result=build_sec_financial_history((fact("CashAndCashEquivalentsAtCarryingValue","100","2026-09-30"),))
    # Missing metrics are already represented as coverage warnings, not contradictory-data flags.
    assert financial_history_quality_checks(result)==()
