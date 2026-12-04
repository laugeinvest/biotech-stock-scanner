import unittest

from v35.sources.sec import SecClient
from v35.universe import normalize_issuer_records


class SecUniverseAdapterTests(unittest.TestCase):
    def test_sec_directory_rows_become_canonical_issuer_listing_records(self):
        rows = [
            {"ticker": "ABC", "cik": "1234", "legal_name": "ABC Therapeutics",
             "exchange": "Nasdaq"},
            {"ticker": "ABC.A", "cik": "1234", "legal_name": "ABC Therapeutics",
             "exchange": "New York Stock Exchange"},
        ]
        records = SecClient.to_issuer_records(rows, "2026-12-04T00:00:00Z")
        report = normalize_issuer_records(records)
        self.assertEqual(report.unique_issuer_count, 1)
        self.assertEqual(report.unique_listing_count, 2)
        issuer = next(iter(report.issuers.values()))
        self.assertEqual(issuer.issuer_id, "CIK:0000001234")
        self.assertEqual({x.exchange_mic for x in report.listings.values()}, {"XNAS", "XNYS"})

    def test_unknown_exchange_is_not_guessed(self):
        rows = [{"ticker": "XYZ", "cik": "99", "legal_name": "XYZ Bio",
                 "exchange": "Unmapped Exchange"}]
        records = SecClient.to_issuer_records(rows, "2026-12-04T00:00:00Z")
        self.assertEqual(records[0].listing.exchange_mic, None)

    def test_incomplete_rows_are_skipped(self):
        records = SecClient.to_issuer_records([
            {"ticker": "", "cik": "1", "legal_name": "Missing Ticker"},
            {"ticker": "OK", "cik": None, "legal_name": "Missing CIK"},
        ])
        self.assertEqual(records, [])


if __name__ == "__main__":
    unittest.main()
