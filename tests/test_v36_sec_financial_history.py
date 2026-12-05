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


def test_runway_requires_four_contiguous_quarters_and_marks_estimate_unverified():
    from v36.sec_financial_history import estimate_sec_cash_runway
    rows=(
        fact("CashAndCashEquivalentsAtCarryingValue","120","2026-09-30",None,"cash"),
        fact("NetCashProvidedByUsedInOperatingActivities","-30","2025-12-31","2025-10-01","q4-25"),
        fact("NetCashProvidedByUsedInOperatingActivities","-30","2026-03-31","2026-01-01","q1-26"),
        fact("NetCashProvidedByUsedInOperatingActivities","-30","2026-06-30","2026-04-01","q2-26"),
        fact("NetCashProvidedByUsedInOperatingActivities","-30","2026-09-30","2026-07-01","q3-26"),
    )
    history=build_sec_financial_history(rows)
    result=estimate_sec_cash_runway(history)
    assert result.status=="ESTIMATED_UNVERIFIED"
    assert result.months==Decimal("12.0")
    assert result.quarters_used==4

def test_runway_refuses_gapped_or_insufficient_quarter_history():
    from v36.sec_financial_history import estimate_sec_cash_runway
    rows=(fact("CashAndCashEquivalentsAtCarryingValue","120","2026-09-30",None,"cash"),
          fact("NetCashProvidedByUsedInOperatingActivities","-30","2026-03-31","2026-01-01","q1"),
          fact("NetCashProvidedByUsedInOperatingActivities","-30","2026-09-30","2026-07-01","q3"))
    result=estimate_sec_cash_runway(build_sec_financial_history(rows))
    assert result.status=="INSUFFICIENT_HISTORY"

def test_runway_flags_cash_flow_after_cash_balance_date():
    from v36.sec_financial_history import estimate_sec_cash_runway
    rows=(fact("CashAndCashEquivalentsAtCarryingValue","120","2026-06-30",None,"cash"),
          fact("NetCashProvidedByUsedInOperatingActivities","-30","2026-09-30","2026-07-01","q3"))
    result=estimate_sec_cash_runway(build_sec_financial_history(rows))
    assert result.status=="INCOMPARABLE"

def test_runway_rejects_negative_cash_balance():
    from v36.sec_financial_history import estimate_sec_cash_runway
    rows=(fact("CashAndCashEquivalentsAtCarryingValue","-10","2026-09-30",None,"cash"),
          fact("NetCashProvidedByUsedInOperatingActivities","-30","2025-12-31","2025-10-01","q4-25"),
          fact("NetCashProvidedByUsedInOperatingActivities","-30","2026-03-31","2026-01-01","q1-26"),
          fact("NetCashProvidedByUsedInOperatingActivities","-30","2026-06-30","2026-04-01","q2-26"),
          fact("NetCashProvidedByUsedInOperatingActivities","-30","2026-09-30","2026-07-01","q3-26"))
    result=estimate_sec_cash_runway(build_sec_financial_history(rows))
    assert result.status=="INVALID_CASH_BALANCE"

def test_issuer_profile_reconciles_debt_only_when_components_match():
    rows=(fact("LongTermDebtCurrent","10","2026-09-30",None,"current"),
          fact("LongTermDebtNoncurrent","90","2026-09-30",None,"noncurrent"))
    result=build_sec_financial_history(rows)
    assert result.debt_position.total==Decimal("100")
    assert result.debt_position.status=="RECONCILED"

def test_issuer_profile_exposes_reconciled_share_count_candidate():
    rows=(fact("EntityCommonStockSharesOutstanding","1000000","2026-09-30",None,"shares","shares"),)
    result=build_sec_financial_history(rows)
    assert result.share_count_position.shares==1000000
    assert result.share_count_position.status=="CANDIDATE"


def test_runway_prefers_aligned_fcf_over_cfo_when_both_are_available():
    from v36.sec_financial_history import estimate_sec_cash_runway
    rows=[fact("CashAndCashEquivalentsAtCarryingValue","120","2026-09-30",None,"cash")]
    periods=(("2025-12-31","2025-10-01","q4"),("2026-03-31","2026-01-01","q1"),
             ("2026-06-30","2026-04-01","q2"),("2026-09-30","2026-07-01","q3"))
    for end,start,label in periods:
        rows.append(fact("NetCashProvidedByUsedInOperatingActivities","-30",end,start,label+"-cfo"))
        rows.append(fact("PaymentsToAcquirePropertyPlantAndEquipment","10",end,start,label+"-capex"))
    result=estimate_sec_cash_runway(build_sec_financial_history(tuple(rows)))
    assert result.status=="ESTIMATED_UNVERIFIED"
    assert result.months==Decimal("9.0")
    assert "free cash flow" in result.reason
