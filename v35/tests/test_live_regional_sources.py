"""Live smoke checks for public regional disclosure entry points.

Credential-gated issuer APIs run only when their secrets are configured.
A skipped credential test is not counted as a verified market integration.
"""
from __future__ import annotations

import os
import unittest
from datetime import date, timedelta

import requests

from v35.sources.regional import (
    CompaniesHouseClient,
    asx_announcement_search_url,
    sedar_public_profile_search_url,
)
from v35.sources.edinet import EdinetClient


@unittest.skipUnless(os.getenv("V35_LIVE_TESTS") == "1", "live source smoke tests are opt-in")
class LiveRegionalSourceSmokeTest(unittest.TestCase):
    def test_asx_public_announcements_page_is_reachable(self):
        response = requests.get(asx_announcement_search_url(""), timeout=30)
        response.raise_for_status()
        self.assertIn("announcements", response.url.lower())
        self.assertTrue(
            "announcements" in response.text.lower() or "company name" in response.text.lower(),
            "ASX page responded but expected announcement content was not present",
        )

    def test_sedar_plus_public_discovery_page_is_reachable(self):
        response = requests.get(sedar_public_profile_search_url(""), timeout=30)
        response.raise_for_status()
        self.assertTrue(
            "sedar" in response.url.lower() or "sedar" in response.text.lower(),
            "SEDAR+ public portal did not return recognizable content",
        )

    @unittest.skipUnless(os.getenv("COMPANIES_HOUSE_API_KEY"), "Companies House API key not configured")
    def test_companies_house_live_company_search(self):
        client = CompaniesHouseClient(os.environ["COMPANIES_HOUSE_API_KEY"])
        rows = client.search_companies("AstraZeneca", items_per_page=5)
        self.assertTrue(rows, "Companies House returned no AstraZeneca results")
        self.assertTrue(any(row.get("company_number") for row in rows))

    @unittest.skipUnless(os.getenv("EDINET_API_KEY"), "EDINET API key not configured")
    def test_edinet_live_document_list(self):
        client = EdinetClient(os.environ["EDINET_API_KEY"], min_interval_seconds=0)
        payload = client.list_documents(date.today() - timedelta(days=2), include_documents=False)
        self.assertIn("metadata", payload)
        self.assertEqual(str(payload["metadata"].get("status", "200")), "200")
        self.assertIsInstance(payload.get("results", []), list)


if __name__ == "__main__":
    unittest.main()
