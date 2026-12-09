import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal

from v36.financial_reconciliation import (
    FinancialFactObservation,
    reconcile_financial_facts,
)
from v36.models import FinancialFact


def observation(issuer, concept, value, source, currency="USD",
                period=date(2025, 12, 31), unit="currency", verified=False,
                independence_group=None):
    fact = FinancialFact(
        value=Decimal(str(value)),
        currency=currency,
        period_end=period,
        source_url=f"https://{source}.example/filing",
        source_name=source,
        retrieved_at=date(2026, 2, 1),
        unit=unit,
        verified=verified,
    )
    return FinancialFactObservation(issuer, concept, fact, independence_group)


class FinancialReconciliationTests(unittest.TestCase):
    def test_missing_observations_are_explicit(self):
        result = reconcile_financial_facts((), "issuer-1", "cash")
        self.assertEqual(result.status, "MISSING")
        self.assertIsNone(result.value)
        self.assertEqual(result.observation_count, 0)

    def test_filters_to_requested_issuer_and_concept(self):
        rows = (
            observation("issuer-1", "cash", "100", "sec"),
            observation("issuer-2", "cash", "200", "dart"),
            observation("issuer-1", "debt", "300", "edinet"),
        )
        result = reconcile_financial_facts(rows, "issuer-1", "cash")
        self.assertEqual(result.status, "SINGLE_SOURCE")
        self.assertEqual(result.value, Decimal("100"))

    def test_matching_values_are_corroborated_only_with_explicit_independence(self):
        rows = (
            observation("issuer-1", "cash", "100", "sec",
                        independence_group="regulator-filing"),
            observation("issuer-1", "cash", "100", "issuer",
                        independence_group="audited-bank-confirmation"),
        )
        result = reconcile_financial_facts(rows, "issuer-1", "cash")
        self.assertEqual(result.status, "CORROBORATED")
        self.assertEqual(result.value, Decimal("100"))
        self.assertEqual(result.independent_source_count, 2)
        self.assertFalse(result.all_observations_verified)
        self.assertIn("not proof", result.warning)

    def test_different_urls_and_hosts_do_not_prove_independence(self):
        first = observation("issuer-1", "cash", "100", "sec")
        second = observation("issuer-1", "cash", "100", "issuer")
        result = reconcile_financial_facts((first, second), "issuer-1", "cash")
        self.assertEqual(result.status, "SINGLE_SOURCE")
        self.assertEqual(result.independent_source_count, 0)
        self.assertIn("not been established", result.warning)

    def test_same_independence_group_counts_once(self):
        rows = (
            observation("issuer-1", "cash", "100", "sec",
                        independence_group="same-underlying-filing"),
            observation("issuer-1", "cash", "100", "mirror",
                        independence_group="same-underlying-filing"),
        )
        result = reconcile_financial_facts(rows, "issuer-1", "cash")
        self.assertEqual(result.status, "SINGLE_SOURCE")
        self.assertEqual(result.independent_source_count, 1)

    def test_blank_independence_group_is_rejected(self):
        row = observation("issuer-1", "cash", "100", "sec")
        with self.assertRaises(ValueError):
            reconcile_financial_facts(
                (replace(row, independence_group=" "),), "issuer-1", "cash"
            )

    def test_conflicting_values_are_not_averaged_or_selected(self):
        rows = (
            observation("issuer-1", "cash", "100", "sec"),
            observation("issuer-1", "cash", "120", "issuer"),
        )
        result = reconcile_financial_facts(rows, "issuer-1", "cash")
        self.assertEqual(result.status, "CONFLICTING_VALUES")
        self.assertIsNone(result.value)
        self.assertEqual(result.independent_source_count, 0)
        self.assertEqual(len(result.source_urls), 2)

    def test_different_periods_are_not_mixed(self):
        rows = (
            observation("issuer-1", "cash", "100", "sec"),
            observation("issuer-1", "cash", "120", "issuer",
                        period=date(2024, 12, 31)),
        )
        result = reconcile_financial_facts(rows, "issuer-1", "cash")
        self.assertEqual(result.status, "MULTIPLE_PERIODS")
        self.assertIsNone(result.value)
        self.assertIsNone(result.period_end)

    def test_different_currency_or_units_are_incomparable(self):
        rows = (
            observation("issuer-1", "cash", "100", "sec", currency="USD"),
            observation("issuer-1", "cash", "90", "issuer", currency="EUR"),
        )
        result = reconcile_financial_facts(rows, "issuer-1", "cash")
        self.assertEqual(result.status, "INCOMPARABLE")
        self.assertIsNone(result.value)

    def test_single_source_is_not_mislabeled_as_corroborated(self):
        rows = (
            observation("issuer-1", "cash", "100", "sec", verified=True),
            observation("issuer-1", "cash", "100", "sec", verified=True),
        )
        result = reconcile_financial_facts(rows, "issuer-1", "cash")
        self.assertEqual(result.status, "SINGLE_SOURCE")
        self.assertEqual(result.independent_source_count, 0)
        self.assertTrue(result.all_observations_verified)

    def test_conflict_is_exposed_in_unified_issuer_profile(self):
        from v36.biotech_candidates import BiotechCandidateAssessment
        from v36.issuer_profile import build_issuer_profile
        rows = (
            observation("issuer-1", "cash", "100", "sec"),
            observation("issuer-1", "cash", "120", "issuer"),
        )
        resolution = reconcile_financial_facts(rows, "issuer-1", "cash")
        assessment = BiotechCandidateAssessment(
            "issuer-1", "REVIEW", ("PIPELINE_DISCLOSURE",), 0, 1,
            ("https://issuer.example/pipeline",), "Review only",
        )
        profile = build_issuer_profile(
            "issuer-1", "2026-12-05", assessment,
            financial_reconciliations=(resolution,),
        )
        self.assertEqual(profile.financial_reconciliations, (resolution,))
        self.assertTrue(any("cash reconciliation status: CONFLICTING_VALUES" in item
                            for item in profile.warnings))

    def test_profile_rejects_reconciliation_for_another_issuer(self):
        from v36.biotech_candidates import BiotechCandidateAssessment
        from v36.issuer_profile import build_issuer_profile
        resolution = reconcile_financial_facts(
            (observation("issuer-2", "cash", "100", "sec"),),
            "issuer-2", "cash",
        )
        assessment = BiotechCandidateAssessment(
            "issuer-1", "REVIEW", ("PIPELINE_DISCLOSURE",), 0, 1,
            ("https://issuer.example/pipeline",), "Review only",
        )
        with self.assertRaises(ValueError):
            build_issuer_profile(
                "issuer-1", "2026-12-05", assessment,
                financial_reconciliations=(resolution,),
            )

    def test_blank_identity_is_rejected(self):
        with self.assertRaises(ValueError):
            reconcile_financial_facts((), "", "cash")
        with self.assertRaises(ValueError):
            reconcile_financial_facts((), "issuer-1", " ")


if __name__ == "__main__":
    unittest.main()
