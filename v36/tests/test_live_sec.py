"""Opt-in live SEC Company Facts smoke/coverage test.

Run with V36_LIVE_SEC=1. Uses a small fixed issuer sample and one request per
issuer; extraction failures are reported as coverage gaps, not fabricated zeros.
"""
import os
import unittest

from v36.sec_client import SecEdgarClient, SecRequestError


SAMPLE_ISSUERS = {
    "Amgen": "318154",
    "Gilead Sciences": "882095",
    "Regeneron": "872589",
    "Moderna": "1682852",
    "Vertex Pharmaceuticals": "875320",
}


@unittest.skipUnless(os.getenv("V36_LIVE_SEC") == "1", "set V36_LIVE_SEC=1 for live SEC checks")
class LiveSecCompanyFactsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        user_agent = os.getenv("SEC_USER_AGENT", "V36 Biotech Research Scanner superlauge99@gmail.com")
        cls.client = SecEdgarClient(user_agent, timeout=40, max_retries=2,
                                    min_interval_seconds=0.15)

    def test_live_companyfacts_coverage_sample(self):
        from v36.sec_financials import extract_financial_snapshot

        fetched = 0
        extracted = 0
        gaps = []
        for name, cik in SAMPLE_ISSUERS.items():
            payload = self.client.companyfacts(cik)
            self.assertEqual(str(payload.get("cik", "")).zfill(10), cik.zfill(10),
                             f"CIK identity mismatch for {name}")
            self.assertTrue(isinstance(payload.get("facts"), dict),
                            f"Missing facts object for {name}")
            fetched += 1
            try:
                snapshot = extract_financial_snapshot(payload)
            except LookupError as exc:
                gaps.append(f"{name}: no supported matched cash/OCF pair ({exc})")
                continue
            self.assertEqual(snapshot.cik, cik.zfill(10))
            self.assertEqual(snapshot.currency, "USD")
            self.assertIn(snapshot.status, {"EXTRACTED_REQUIRES_VALIDATION"})
            extracted += 1
            print(
                f"V36_SEC_SAMPLE {name} CIK={cik} EXTRACTED "
                f"cash_concept={snapshot.cash.concept} "
                f"ocf_concept={snapshot.operating_cash_flow.concept} "
                f"form={snapshot.cash.form} filed={snapshot.cash.filing_date} "
                f"period_end={snapshot.cash.period_end} "
                f"cash={snapshot.cash.value} ocf={snapshot.operating_cash_flow.value}"
            )

        print(f"V36_SEC_COVERAGE fetched={fetched}/{len(SAMPLE_ISSUERS)} "
              f"extracted={extracted}/{len(SAMPLE_ISSUERS)}")
        for gap in gaps:
            print("V36_SEC_GAP " + gap)
        self.assertEqual(fetched, len(SAMPLE_ISSUERS))


if __name__ == "__main__":
    unittest.main()
