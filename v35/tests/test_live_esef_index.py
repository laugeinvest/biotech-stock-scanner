"""Live test of the public filings.xbrl.org ESEF index."""
import os
import unittest

from v35.sources.esef_index import ESEFIndexClient


@unittest.skipUnless(os.getenv("V35_LIVE_TESTS") == "1", "live source smoke tests are opt-in")
class LiveESEFIndexSmokeTest(unittest.TestCase):
    def test_public_2025_index_is_reachable_and_has_filing_records(self):
        client = ESEFIndexClient()
        payload = client.fetch_year_index(2025)
        rows = client.records(payload)
        self.assertTrue(rows, "ESEF 2025 index returned no filing records")
        normalized = [client.normalize_filing(row) for row in rows[:20]]
        self.assertTrue(any(row["lei"] or row["entity_name"] for row in normalized),
                        f"Index rows lack linked entity metadata; sample={rows[0]!r}")


if __name__ == "__main__":
    unittest.main()
