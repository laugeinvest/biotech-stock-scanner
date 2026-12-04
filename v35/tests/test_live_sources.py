"""Opt-in live smoke tests for public upstream source connectivity.

These tests verify a small, known-good record from the real upstream APIs.
They do not imply global issuer-universe coverage or financial-data completeness.
"""
import os
import unittest

from v35.sources.sec import SecClient
from v35.sources.clinicaltrials import ClinicalTrialsClient


@unittest.skipUnless(os.getenv("V35_LIVE_TESTS") == "1", "live source smoke tests are opt-in")
class LivePublicSourceSmokeTest(unittest.TestCase):
    def test_sec_pfizer_submissions_and_companyfacts(self):
        client = SecClient("V35 biotech scanner contact superlauge99@gmail.com")
        tickers = client.company_tickers()
        self.assertIn("PFE", tickers)
        self.assertEqual(tickers["PFE"]["cik"], "0000078003")

        submissions = client.submissions("78003")
        self.assertEqual(str(submissions.get("cik")).zfill(10), "0000078003")
        self.assertTrue(submissions.get("filings", {}).get("recent", {}).get("form"))

        facts = client.company_facts("78003")
        self.assertTrue(facts.get("facts"))
        self.assertIn("entityName", facts)

    def test_sec_exchange_issuer_directory_live_import(self):
        client = SecClient("V35 biotech scanner contact superlauge99@gmail.com")
        rows = client.company_ticker_universe()
        self.assertGreater(len(rows), 1000, "SEC exchange directory unexpectedly small")
        self.assertTrue(any(row["ticker"] == "PFE" for row in rows))
        records = client.to_issuer_records(rows[:100])
        self.assertGreater(len(records), 50)
        self.assertTrue(all(record.evidence.source_url.startswith("https://www.sec.gov/")
                            for record in records))

    def test_clinicaltrials_live_sponsor_search(self):
        client = ClinicalTrialsClient(timeout=30)
        studies = client.search("Pfizer", page_size=5)
        self.assertTrue(studies, "ClinicalTrials.gov returned no Pfizer sponsor studies")
        sponsor_names = [client.sponsor_name(study) for study in studies]
        self.assertTrue(any(name for name in sponsor_names))
        self.assertTrue(any(client.normalize(study)["nct_id"].startswith("NCT") for study in studies))


if __name__ == "__main__":
    unittest.main()
