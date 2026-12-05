from datetime import date, datetime, timezone
from decimal import Decimal
from v36.sec_xbrl import SecXbrlFact
from v36.sec_periods import derive_quarterly_cash_flows

def fact(value,start,end,accn):
    return SecXbrlFact("0000000123","us-gaap","NetCashProvidedByUsedInOperatingActivities",
        "Net cash from operations",Decimal(value),"USD",start,end,"10-Q",end,accn,None,
        "https://data.sec.gov/example",datetime(2026,12,5,tzinfo=timezone.utc))

def test_derives_second_quarter_from_comparable_ytd_values():
    q1=fact("-10","2026-01-01","2026-03-31","0001-26-000001")
    h1=fact("-27","2026-01-01","2026-06-30","0001-26-000002")
    result=derive_quarterly_cash_flows((q1,h1))
    q2=[x for x in result if x.end==date(2026,6,30)]
    assert len(q2)==1 and q2[0].value==Decimal("-17")
    assert len(q2[0].source_urls)==1
    assert len(q2[0].accession_numbers)==2
    assert "subtracting" in q2[0].method

def test_derives_q4_from_annual_and_nine_month_cumulative_values():
    nine=fact("-80","2025-01-01","2025-09-30","0001-25-000009")
    annual=fact("-110","2025-01-01","2025-12-31","0001-25-000010")
    result=derive_quarterly_cash_flows((nine,annual))
    q4=[x for x in result if x.end==date(2025,12,31)]
    assert len(q4)==1 and q4[0].value==Decimal("-30")

def test_does_not_mix_different_fiscal_year_starts_or_units():
    rows=(fact("-10","2026-01-01","2026-03-31","a"),
          fact("-27","2026-02-01","2026-06-30","b"),
          SecXbrlFact("1","us-gaap","NetCashProvidedByUsedInOperatingActivities","CFO",
              Decimal("-27"),"shares","2026-01-01","2026-06-30","10-Q","2026-08-01","c",None,
              "https://data.sec.gov/example",datetime(2026,12,5,tzinfo=timezone.utc)))
    result=derive_quarterly_cash_flows(rows)
    assert len(result)==1 and result[0].end==date(2026,3,31)

def test_conflicting_duplicate_periods_are_omitted():
    a=fact("-10","2026-01-01","2026-03-31","a")
    b=fact("-11","2026-01-01","2026-03-31","b")
    assert derive_quarterly_cash_flows((a,b))==()

def test_ttm_operating_cash_flow_requires_eight_contiguous_quarters_for_trend():
    from v36.sec_periods import summarize_operating_cash_flow_trend
    periods=[
        ("2024-01-01","2024-03-31"),("2024-04-01","2024-06-30"),
        ("2024-07-01","2024-09-30"),("2024-10-01","2024-12-31"),
        ("2025-01-01","2025-03-31"),("2025-04-01","2025-06-30"),
        ("2025-07-01","2025-09-30"),("2025-10-01","2025-12-31")]
    rows=tuple(fact("-30" if i<4 else "-20",start,end,f"acc-{i}") for i,(start,end) in enumerate(periods))
    result=summarize_operating_cash_flow_trend(rows)
    assert result is not None
    assert result.trailing_twelve_months==Decimal("-80")
    assert result.prior_trailing_twelve_months==Decimal("-120")
    assert result.direction=="IMPROVING"

def test_ttm_is_not_reported_for_gapped_quarter_history():
    from v36.sec_periods import summarize_operating_cash_flow_trend
    rows=(fact("-10","2026-01-01","2026-03-31","a"),
          fact("-20","2026-07-01","2026-09-30","b"),
          fact("-30","2026-10-01","2026-12-31","c"),
          fact("-40","2027-01-01","2027-03-31","d"))
    assert summarize_operating_cash_flow_trend(rows) is None

def test_identical_duplicate_quarters_merge_provenance_instead_of_disappearing():
    a=fact("-10","2026-01-01","2026-03-31","0001-26-000001")
    b=fact("-10","2026-01-01","2026-03-31","0001-26-000002")
    result=derive_quarterly_cash_flows((a,b))
    assert len(result)==1
    assert result[0].value==Decimal("-10")
    assert set(result[0].accession_numbers)=={"0001-26-000001","0001-26-000002"}
