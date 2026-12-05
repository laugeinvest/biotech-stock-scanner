import unittest
from datetime import datetime, timezone
from decimal import Decimal

from v36.sec_periods import derive_quarterly_cash_flows, summarize_operating_cash_flow_trend
from v36.sec_xbrl import SecXbrlFact


def cfo(value, start, end, filed="2026-02-01", accession="0000000000-26-000001"):
    return SecXbrlFact(
        cik="0000000001",
        taxonomy="us-gaap",
        concept="NetCashProvidedByUsedInOperatingActivities",
        label="Net cash provided by operating activities",
        value=Decimal(str(value)),
        unit="USD",
        start=start,
        end=end,
        form="10-K",
        filed=filed,
        accession_number=accession,
        frame=None,
        source_url="https://data.sec.gov/companyfacts",
        retrieved_at=datetime(2026, 2, 2, tzinfo=timezone.utc),
    )


class QuarterlyCashFlowDerivationTests(unittest.TestCase):
    def test_derives_quarters_from_same_start_ytd_facts(self):
        facts = (
            cfo("100", "2025-01-01", "2025-03-31"),
            cfo("230", "2025-01-01", "2025-06-30"),
            cfo("360", "2025-01-01", "2025-09-30"),
            cfo("500", "2025-01-01", "2025-12-31"),
        )
        quarters = derive_quarterly_cash_flows(facts)
        self.assertEqual(len(quarters), 4)
        self.assertEqual([row.value for row in quarters], [
            Decimal("100"), Decimal("130"), Decimal("130"), Decimal("140")
        ])
        self.assertEqual([row.method for row in quarters].count(
            "derived by subtracting prior same-start cumulative SEC fact"), 3)

    def test_does_not_mix_different_fiscal_year_starts(self):
        facts = (
            cfo("100", "2025-01-01", "2025-03-31"),
            cfo("230", "2025-04-01", "2025-06-30",
                accession="0000000000-26-000002"),
        )
        quarters = derive_quarterly_cash_flows(facts)
        self.assertEqual(len(quarters), 1)
        self.assertEqual(quarters[0].value, Decimal("100"))

    def test_conflicting_duplicate_quarter_is_quarantined(self):
        facts = (
            cfo("100", "2025-01-01", "2025-03-31"),
            cfo("120", "2025-01-01", "2025-03-31",
                accession="0000000000-26-000002"),
        )
        self.assertEqual(derive_quarterly_cash_flows(facts), ())

    def test_matching_duplicate_quarter_keeps_both_sources(self):
        facts = (
            cfo("100", "2025-01-01", "2025-03-31"),
            cfo("100", "2025-01-01", "2025-03-31",
                accession="0000000000-26-000002"),
        )
        quarters = derive_quarterly_cash_flows(facts)
        self.assertEqual(len(quarters), 1)
        self.assertEqual(len(quarters[0].accession_numbers), 2)

    def test_ttm_trend_requires_four_contiguous_quarters(self):
        facts = (
            cfo("100", "2025-01-01", "2025-03-31"),
            cfo("230", "2025-01-01", "2025-06-30"),
            cfo("360", "2025-01-01", "2025-09-30"),
            cfo("500", "2025-01-01", "2025-12-31"),
        )
        trend = summarize_operating_cash_flow_trend(facts)
        self.assertIsNotNone(trend)
        self.assertEqual(trend.trailing_twelve_months, Decimal("500"))
        self.assertEqual(trend.direction, "INSUFFICIENT_HISTORY")

    def test_ttm_trend_is_unavailable_for_gapped_quarters(self):
        facts = (
            cfo("100", "2025-01-01", "2025-03-31"),
            cfo("230", "2025-01-01", "2025-06-30"),
            cfo("500", "2025-01-01", "2025-12-31"),
        )
        self.assertIsNone(summarize_operating_cash_flow_trend(facts))


if __name__ == "__main__":
    unittest.main()
