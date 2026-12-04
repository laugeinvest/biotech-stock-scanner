import unittest
from v35.coverage import IssuerSample, MarketEvidence, evaluate_global_coverage, REQUIRED_MARKETS


class GlobalCoverageGateTests(unittest.TestCase):
    def test_empty_universe_never_claims_global_ready(self):
        report = evaluate_global_coverage([], [])
        self.assertFalse(report["global_ready"])
        self.assertEqual(set(report["markets"]), set(REQUIRED_MARKETS))
        self.assertFalse(any(row["ready"] for row in report["markets"].values()))

    def test_duplicate_tickers_or_issuers_do_not_inflate_coverage(self):
        samples = [
            IssuerSample("US", "CIK:1", "Example Bio", "NASDAQ:EXB",
                         "https://www.sec.gov/example", "0001", True)
            for _ in range(25)
        ]
        evidence = [MarketEvidence("US", "IMPLEMENTED", "PASS", "SEC", "https://www.sec.gov")]
        report = evaluate_global_coverage(samples, evidence)
        self.assertEqual(report["markets"]["US"]["unique_issuers"], 1)
        self.assertFalse(report["markets"]["US"]["ready"])
        self.assertFalse(report["global_ready"])

    def test_market_requires_20_unique_primary_source_live_verified_issuers(self):
        samples = [
            IssuerSample("US", f"CIK:{i}", f"Bio {i}", f"NASDAQ:B{i}",
                         f"https://www.sec.gov/Archives/{i}", f"doc-{i}", True)
            for i in range(20)
        ]
        evidence = [MarketEvidence("US", "IMPLEMENTED", "PASS", "SEC", "https://www.sec.gov")]
        report = evaluate_global_coverage(samples, evidence)
        self.assertTrue(report["markets"]["US"]["ready"])
        self.assertFalse(report["global_ready"])

    def test_unverified_source_rows_do_not_count(self):
        samples = [
            IssuerSample("US", f"CIK:{i}", f"Bio {i}", f"NASDAQ:B{i}",
                         f"https://www.sec.gov/Archives/{i}", f"doc-{i}", False)
            for i in range(20)
        ]
        evidence = [MarketEvidence("US", "IMPLEMENTED", "PASS", "SEC", "https://www.sec.gov")]
        report = evaluate_global_coverage(samples, evidence)
        self.assertFalse(report["markets"]["US"]["ready"])


if __name__ == "__main__":
    unittest.main()
