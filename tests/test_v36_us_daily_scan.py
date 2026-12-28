import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from v36.issuers import Issuer, Listing
from v36_us_daily_scan import build_listing_rows, should_run_scheduled, write_snapshot


class V36UsDailyScanTests(unittest.TestCase):
    def test_scheduled_guard_accepts_cet_eight_and_delayed_invocation(self):
        self.assertTrue(should_run_scheduled(datetime(2026, 12, 14, 7, 0, tzinfo=timezone.utc)))
        self.assertTrue(should_run_scheduled(datetime(2026, 12, 14, 10, 30, tzinfo=timezone.utc)))

    def test_scheduled_guard_accepts_cest_nine(self):
        self.assertTrue(should_run_scheduled(datetime(2026, 7, 14, 7, 0, tzinfo=timezone.utc)))

    def test_scheduled_guard_rejects_before_local_eight(self):
        self.assertFalse(should_run_scheduled(datetime(2026, 12, 14, 6, 59, tzinfo=timezone.utc)))
        self.assertFalse(should_run_scheduled(datetime(2026, 7, 14, 5, 59, tzinfo=timezone.utc)))

    def test_scheduled_guard_requires_timezone_aware_datetime(self):
        with self.assertRaises(ValueError):
            should_run_scheduled(datetime(2026, 12, 14, 8, 0))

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


    def test_daily_workflow_runs_full_biotech_scan_and_requires_report_artifacts(self):
        workflow = Path(".github/workflows/v36-us-sec-daily.yml").read_text(encoding="utf-8")
        self.assertIn("python v36_sec_biotech_scan.py --output-dir reports/v36-us-biotech", workflow)
        self.assertIn('report.get("report_type") != "US_SEC_BIOTECH_ANALYSIS"', workflow)
        self.assertIn('{"ANALYSIS_GENERATED", "NO_CANDIDATES", "PARTIAL_ANALYSIS"}', workflow)
        self.assertIn("path: reports/v36-us-biotech/", workflow)
        self.assertIn("ref: ${{ github.sha }}", workflow)
        self.assertIn("if-no-files-found: error", workflow)
        self.assertNotIn("python v36_us_daily_scan.py", workflow)

if __name__ == "__main__":
    unittest.main()
