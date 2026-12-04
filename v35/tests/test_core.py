import unittest
from v35.core import EvidenceStatus, FieldAssessment, SourceEvidence, stable_issuer_id, conservative_score, FinancialFact

class CoreContractsTest(unittest.TestCase):
    def test_missing_data_does_not_become_zero(self):
        score = conservative_score({"clinical": 90, "cash": None}, {"dilution": None}, 0.9, 0.4)
        self.assertIsNone(score.opportunity_score)
        self.assertIn("INSUFFICIENT_DATA_COVERAGE", score.hard_warnings)

    def test_unknown_cannot_carry_value(self):
        with self.assertRaises(ValueError):
            FieldAssessment(0, EvidenceStatus.UNKNOWN, 0.2)

    def test_identifier_prefers_lei(self):
        self.assertEqual(stable_issuer_id("US", "Example Inc", lei="549300ABC"), "LEI:549300ABC")

    def test_financial_comparability_requires_same_currency_and_period(self):
        e = SourceEvidence("test", "https://example.com", "2026-01-01T00:00:00Z")
        a = FinancialFact("x", "cash", 100, "USD", "USD", "2025-01-01", "2025-12-31", "2026-02-01", EvidenceStatus.VERIFIED, e, "XBRL")
        b = FinancialFact("x", "burn", 20, "EUR", "EUR", "2025-01-01", "2025-12-31", "2026-02-01", EvidenceStatus.VERIFIED, e, "XBRL")
        self.assertFalse(a.comparable_with(b))

if __name__ == "__main__": unittest.main()
