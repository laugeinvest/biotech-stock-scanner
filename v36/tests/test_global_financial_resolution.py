import unittest
from datetime import date, datetime, timezone
from decimal import Decimal

from v36.esef_metrics import EsefMetricCandidate, EsefPeriod
from v36.esef_resolution import resolve_latest_esef_metric
from v36.sec_metrics import select_latest_instant_candidates
from v36.sec_xbrl import SecXbrlFact


def esef_candidate(value, unit="iso4217:EUR", metric="cash",
                   start=None, end=date(2025, 12, 31), instant=True,
                   source="https://issuer.example/report"):
    return EsefMetricCandidate(
        metric=metric,
        concept="ifrs-full:CashAndCashEquivalents",
        value=Decimal(str(value)),
        unit=unit,
        period=EsefPeriod("ctx", start, end, instant, False),
        source_url=source,
        retrieved_at=datetime(2026, 2, 1, tzinfo=timezone.utc),
        decimals="0",
        warning="candidate only",
    )


def sec_fact(concept, value, end, unit="USD", start=None, filed="2026-02-01",
             accession="0000000000-26-000001"):
    return SecXbrlFact(
        cik="0000000001",
        taxonomy="us-gaap",
        concept=concept,
        label=concept,
        value=Decimal(str(value)),
        unit=unit,
        start=start,
        end=end,
        form="10-K",
        filed=filed,
        accession_number=accession,
        frame=None,
        source_url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json",
        retrieved_at=datetime(2026, 2, 2, tzinfo=timezone.utc),
    )


class EsefResolutionTests(unittest.TestCase):
    def test_conflicting_latest_values_are_not_silently_selected(self):
        rows = (
            esef_candidate("100", source="https://issuer.example/a"),
            esef_candidate("110", source="https://issuer.example/b"),
        )
        result = resolve_latest_esef_metric(rows, "cash")
        self.assertEqual(result.status, "AMBIGUOUS_VALUE")
        self.assertIsNone(result.value)
        self.assertEqual(result.candidate_count, 2)
        self.assertEqual(len(result.source_urls), 2)

    def test_mixed_units_are_incomparable(self):
        rows = (
            esef_candidate("100", unit="iso4217:EUR"),
            esef_candidate("100", unit="iso4217:USD"),
        )
        result = resolve_latest_esef_metric(rows, "cash")
        self.assertEqual(result.status, "INCOMPARABLE_UNIT")
        self.assertIsNone(result.value)

    def test_different_latest_period_contexts_are_ambiguous(self):
        rows = (
            esef_candidate("100", start=date(2025, 1, 1), instant=False),
            esef_candidate("100", start=None, instant=True),
        )
        result = resolve_latest_esef_metric(rows, "cash")
        self.assertEqual(result.status, "AMBIGUOUS_PERIOD")
        self.assertIsNone(result.value)

    def test_matching_candidates_remain_unverified_candidate(self):
        rows = (
            esef_candidate("100"),
            esef_candidate("100", source="https://issuer.example/duplicate"),
        )
        result = resolve_latest_esef_metric(rows, "cash")
        self.assertEqual(result.status, "CANDIDATE")
        self.assertEqual(result.value, Decimal("100"))
        self.assertEqual(result.currency, "EUR")
        self.assertIn("Candidate only", result.warning)

    def test_missing_metric_is_explicit(self):
        result = resolve_latest_esef_metric((), "cash")
        self.assertEqual(result.status, "MISSING")
        self.assertIsNone(result.value)


class SecInstantCandidateTests(unittest.TestCase):
    def test_only_latest_instant_debt_candidates_are_returned(self):
        facts = (
            sec_fact("LongTermDebt", "500", "2025-12-31"),
            sec_fact("LongTermDebt", "450", "2024-12-31"),
            sec_fact("LongTermDebtCurrent", "100", "2025-12-31"),
            sec_fact("LongTermDebtNoncurrent", "400", "2025-12-31"),
            sec_fact("LongTermDebt", "700", "2025-12-31",
                     start="2025-01-01", accession="0000000000-26-000002"),
        )
        rows = select_latest_instant_candidates(facts, "debt")
        self.assertEqual({row.fact.concept for row in rows}, {
            "LongTermDebt", "LongTermDebtCurrent", "LongTermDebtNoncurrent"
        })
        self.assertTrue(all(row.fact.end == "2025-12-31" for row in rows))
        self.assertTrue(all(row.fact.start is None for row in rows))

    def test_share_count_requires_share_units(self):
        facts = (
            sec_fact("EntityCommonStockSharesOutstanding", "1000000",
                     "2025-12-31", unit="shares"),
            sec_fact("EntityCommonStockSharesOutstanding", "1000000",
                     "2025-12-31", unit="USD",
                     accession="0000000000-26-000002"),
        )
        rows = select_latest_instant_candidates(facts, "shares")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].fact.unit, "shares")

    def test_unsupported_instant_metric_is_rejected(self):
        with self.assertRaises(ValueError):
            select_latest_instant_candidates((), "cash")


if __name__ == "__main__":
    unittest.main()
