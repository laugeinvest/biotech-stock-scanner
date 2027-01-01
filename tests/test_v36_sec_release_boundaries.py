"""Offline checks for SEC report release boundaries."""
import unittest
from types import SimpleNamespace

from v36.sec_biotech_report import _candidate_source_coverage, build_sec_biotech_report


def empty_scan(count, facts="NOT_ATTEMPTED", discovery="SUCCESS", filings="NOT_ATTEMPTED"):
    day = "2026-12-30"
    pipeline = SimpleNamespace(
        as_of=day, issuers=(), status="NO_REVIEW_LEADS", universe_count=count,
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": discovery,
            "SEC_COMPANYFACTS": facts,
            "SEC_RECENT_FILINGS": filings,
            "SEC_CASH_RUNWAY": "NOT_ATTEMPTED",
        },
    )
    return build_sec_biotech_report(pipeline, day)


class SecReleaseBoundaries(unittest.TestCase):
    def test_complete_discovery_allows_clean_negative(self):
        self.assertEqual(empty_scan(12)["status"], "NO_CANDIDATES")

    def test_invalid_universe_cannot_certify_a_negative(self):
        for count in (True, False, None, 0, -1, "1"):
            with self.subTest(count=count):
                self.assertEqual(empty_scan(count)["status"], "PARTIAL_ANALYSIS")

    def test_failed_stage_overrides_clean_negative(self):
        result = empty_scan(12, facts="FAILED")
        self.assertEqual(result["source_status"]["SEC"], "FAILED")
        self.assertEqual(result["status"], "PARTIAL_ANALYSIS")

    def test_successful_stages_cannot_substitute_for_universe_size(self):
        result = empty_scan(0, facts="SUCCESS", filings="SUCCESS")
        self.assertEqual(result["status"], "PARTIAL_ANALYSIS")

    def test_partial_discovery_stays_partial(self):
        self.assertEqual(empty_scan(12, discovery="PARTIAL")["status"], "PARTIAL_ANALYSIS")

    def test_unavailable_runway_never_increases_coverage(self):
        for status in ("UNKNOWN", "NOT_AVAILABLE", "", None, "FAILED", "PENDING"):
            with self.subTest(status=status):
                row = SimpleNamespace(cash_runway=SimpleNamespace(status=status))
                self.assertEqual(_candidate_source_coverage(row, "FAILED")["available_domains"], 0)

    def test_historical_runway_counts_once(self):
        row = SimpleNamespace(cash_runway=SimpleNamespace(status="ESTIMATED_HISTORICAL_RUN_RATE"))
        coverage = _candidate_source_coverage(row, "SUCCESS")
        self.assertEqual(coverage["available_domains"], 2)
        self.assertEqual(coverage["ratio"], 2 / 7)
