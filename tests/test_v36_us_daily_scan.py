import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from v36.issuers import Issuer, Listing
from v36_us_daily_scan import build_listing_rows, write_snapshot


class V36UsDailyScanTests(unittest.TestCase):
    def test_build_listing_rows_preserves_multiple_listings(self):
        issuer = Issuer(
            issuer_id="sec-cik-0000000001",
            legal_name="Example Bio Inc.",
            domicile="ZZ",
            listings=(
                Listing("EXB", "NASDAQ", "US", "USD", is_primary=True),
                Listing("EXB.A", "NYSE", "US", "USD", is_primary=False),
            ),
        )
        rows = build_listing_rows((issuer,))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["issuer_id"], "sec-cik-0000000001")
        self.assertEqual({row["ticker"] for row in rows}, {"EXB", "EXB.A"})
        self.assertEqual(sum(row["is_primary"] == "true" for row in rows), 1)

    def test_write_snapshot_marks_scope_and_warnings(self):
        now = datetime(2026, 12, 9, 6, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            csv_path, json_path, summary = write_snapshot(
                [{"issuer_id": "x", "legal_name": "Example", "domicile": "ZZ",
                  "ticker": "EX", "exchange": "NASDAQ", "country": "US",
                  "currency": "USD", "security_type": "COMMON", "isin": "",
                  "is_primary": "true", "source": "SEC EDGAR company_tickers_exchange"}],
                ("source warning",), Path(tmp), now
            )
            self.assertTrue(csv_path.exists())
            self.assertTrue(json_path.exists())
            self.assertEqual(summary["scanner_version"], "V36")
            self.assertEqual(summary["scan_type"], "US_SEC_ISSUER_UNIVERSE_INTAKE")
            self.assertTrue(any("not a biotech-only" in item for item in summary["warnings"]))


if __name__ == "__main__":
    unittest.main()
