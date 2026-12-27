from datetime import datetime, timezone
from decimal import Decimal

from v36.sec_xbrl import SecXbrlFact
from v36.sec_cash_runway import assess_cash_runway


def fact(concept, value, start, end, filed, form="10-Q"):
    return SecXbrlFact(
        cik="0000000123", taxonomy="us-gaap", concept=concept,
        label=concept, value=Decimal(str(value)), unit="USD",
        start=start, end=end, form=form, filed=filed,
        accession_number=f"acc-{filed}", frame=None,
        source_url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000000123.json",
        retrieved_at=datetime(2026, 12, 17, tzinfo=timezone.utc),
    )


def sample_facts():
    return [
        fact("CashAndCashEquivalentsAtCarryingValue", 12_000_000, None,
             "2026-09-30", "2026-11-05"),
        fact("NetCashProvidedByUsedInOperatingActivities", -3_000_000,
             "2026-04-01", "2026-06-30", "2026-08-01"),
        fact("NetCashProvidedByUsedInOperatingActivities", -3_600_000,
             "2026-07-01", "2026-09-30", "2026-11-05"),
    ]


def test_runway_uses_recent_cash_and_two_non_overlapping_quarters():
    result = assess_cash_runway(sample_facts(), "2026-12-17")
    assert result.status == "ESTIMATED_HISTORICAL_RUN_RATE"
    assert result.cash_value == Decimal("12000000")
    assert result.runway_months is not None
    assert result.runway_months > 5
    assert result.cash_period_end == "2026-09-30"
    assert result.burn_period_ends == ("2026-06-30", "2026-09-30")
    assert result.source_urls == (
        "https://data.sec.gov/api/xbrl/companyfacts/CIK0000000123.json",
    )


def test_runway_remains_unknown_with_only_one_quarter():
    result = assess_cash_runway(sample_facts()[:2], "2026-12-17")
    assert result.status == "UNKNOWN"
    assert result.runway_months is None


def test_runway_remains_unknown_when_cash_is_stale():
    facts = [
        fact("CashAndCashEquivalentsAtCarryingValue", 12_000_000, None,
             "2025-12-31", "2026-02-01", form="10-K"),
        *sample_facts()[1:],
    ]
    result = assess_cash_runway(facts, "2026-12-17")
    assert result.status == "UNKNOWN"
    assert result.cash_value is None


def test_runway_remains_unknown_when_ocf_is_positive():
    facts = [
        sample_facts()[0],
        fact("NetCashProvidedByUsedInOperatingActivities", 2_000_000,
             "2026-04-01", "2026-06-30", "2026-08-01"),
        fact("NetCashProvidedByUsedInOperatingActivities", 1_000_000,
             "2026-07-01", "2026-09-30", "2026-11-05"),
    ]
    result = assess_cash_runway(facts, "2026-12-17")
    assert result.status == "UNKNOWN"


def test_runway_ignores_non_usd_and_non_quarterly_facts():
    facts = [
        sample_facts()[0],
        fact("NetCashProvidedByUsedInOperatingActivities", -3_000_000,
             "2026-01-01", "2026-06-30", "2026-08-01"),
        fact("NetCashProvidedByUsedInOperatingActivities", -3_600_000,
             "2026-07-01", "2026-09-30", "2026-11-05"),
    ]
    result = assess_cash_runway(facts, "2026-12-17")
    assert result.status == "UNKNOWN"


def test_runway_validates_as_of_date_and_fact_types():
    import pytest
    with pytest.raises(ValueError):
        assess_cash_runway([], "17-12-2026")
    with pytest.raises(TypeError):
        assess_cash_runway([object()], "2026-12-17")



def test_runway_remains_unknown_when_cash_burn_history_is_stale():
    facts = [
        fact("CashAndCashEquivalentsAtCarryingValue", 12_000_000, None,
             "2026-09-30", "2026-11-05"),
        fact("NetCashProvidedByUsedInOperatingActivities", -3_000_000,
             "2013-01-01", "2013-03-31", "2013-05-01"),
        fact("NetCashProvidedByUsedInOperatingActivities", -3_600_000,
             "2016-01-01", "2016-03-31", "2016-05-01"),
    ]
    result = assess_cash_runway(facts, "2026-12-17")
    assert result.status == "UNKNOWN"
    assert result.runway_months is None
    assert "recent" in result.reason


def test_runway_validates_max_burn_age_days():
    import pytest
    with pytest.raises(ValueError, match="max_burn_age_days"):
        assess_cash_runway(sample_facts(), "2026-12-17", max_burn_age_days=-1)
    with pytest.raises(ValueError, match="max_burn_age_days"):
        assess_cash_runway(sample_facts(), "2026-12-17", max_burn_age_days=True)

def test_runway_remains_unknown_when_quarterly_burn_periods_have_a_gap():
    facts = [
        fact("CashAndCashEquivalentsAtCarryingValue", 12_000_000, None,
             "2026-09-30", "2026-11-05"),
        fact("NetCashProvidedByUsedInOperatingActivities", -3_000_000,
             "2026-01-01", "2026-03-31", "2026-05-01"),
        fact("NetCashProvidedByUsedInOperatingActivities", -3_600_000,
             "2026-07-01", "2026-09-30", "2026-11-05"),
    ]
    result = assess_cash_runway(facts, "2026-10-15")
    assert result.status == "UNKNOWN"
    assert result.runway_months is None
    assert "contiguous" in result.reason


def test_runway_validates_max_period_gap_days():
    import pytest
    with pytest.raises(ValueError, match="max_period_gap_days"):
        assess_cash_runway(sample_facts(), "2026-12-17", max_period_gap_days=-1)
    with pytest.raises(ValueError, match="max_period_gap_days"):
        assess_cash_runway(sample_facts(), "2026-12-17", max_period_gap_days=True)


def test_runway_prefers_unrestricted_cash_when_same_filing_reports_both_concepts():
    facts = [
        fact("CashAndCashEquivalentsAtCarryingValue", 10_000_000, None,
             "2026-09-30", "2026-11-05"),
        fact("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", 15_000_000, None,
             "2026-09-30", "2026-11-05"),
        fact("NetCashProvidedByUsedInOperatingActivities", -3_000_000,
             "2026-04-01", "2026-06-30", "2026-08-01"),
        fact("NetCashProvidedByUsedInOperatingActivities", -3_600_000,
             "2026-07-01", "2026-09-30", "2026-11-05"),
    ]
    result = assess_cash_runway(facts, "2026-12-17")
    assert result.status == "ESTIMATED_HISTORICAL_RUN_RATE"
    assert result.cash_value == Decimal("10000000")



def test_runway_remains_unknown_when_only_combined_restricted_cash_is_reported():
    facts = [
        fact("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", 15_000_000, None,
             "2026-09-30", "2026-11-05"),
        fact("NetCashProvidedByUsedInOperatingActivities", -3_000_000,
             "2026-04-01", "2026-06-30", "2026-08-01"),
        fact("NetCashProvidedByUsedInOperatingActivities", -3_600_000,
             "2026-07-01", "2026-09-30", "2026-11-05"),
    ]
    result = assess_cash_runway(facts, "2026-12-17")
    assert result.status == "UNKNOWN"
    assert result.cash_value is None
    assert result.runway_months is None
    assert "cash balance" in result.reason


def test_runway_excludes_sec_facts_retrieved_after_as_of_date():
    from dataclasses import replace

    facts = [
        replace(
            item,
            retrieved_at=datetime(2026, 12, 18, tzinfo=timezone.utc),
        )
        for item in sample_facts()
    ]

    result = assess_cash_runway(facts, "2026-12-17")

    assert result.status == "UNKNOWN"
    assert result.cash_value is None
    assert result.runway_months is None


def test_runway_keeps_only_pre_cutoff_observations_when_some_are_future_retrieved():
    from dataclasses import replace

    facts = sample_facts()
    facts[0] = replace(
        facts[0],
        retrieved_at=datetime(2026, 12, 18, tzinfo=timezone.utc),
    )

    result = assess_cash_runway(facts, "2026-12-17")

    assert result.status == "UNKNOWN"
    assert result.cash_value is None
