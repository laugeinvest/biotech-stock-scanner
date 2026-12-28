import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from v36_sec_biotech_scan import (
    main,
    partition_clinical_review_issuers,
    resolve_clinical_review_issuers,
)
from v36.issuers import Issuer, Listing


class ClinicalReviewPartitionTests(unittest.TestCase):
    def test_only_sec_biotech_specific_product_or_pipeline_evidence_is_searched(self):
        rows = (
            SimpleNamespace(issuer_id="sec-cik-0000000003", verified_evidence_types=("INDUSTRY_CLASSIFICATION",)),
            SimpleNamespace(issuer_id="sec-cik-0000000002", verified_evidence_types=("REGULATORY_PRODUCT",)),
            SimpleNamespace(issuer_id="sec-cik-0000000004", verified_evidence_types=("CLINICAL_TRIAL",)),
            SimpleNamespace(issuer_id="sec-cik-0000000001", verified_evidence_types=("PIPELINE_DISCLOSURE",)),
        )

        eligible, skipped = partition_clinical_review_issuers(rows)

        self.assertEqual(
            tuple(row.issuer_id for row in eligible),
            ("sec-cik-0000000001", "sec-cik-0000000002"),
        )
        self.assertEqual(
            tuple(row.issuer_id for row in skipped),
            ("sec-cik-0000000003", "sec-cik-0000000004"),
        )

    def test_missing_or_sic_only_evidence_is_not_a_negative_trial_finding(self):
        rows = (
            SimpleNamespace(issuer_id="sec-cik-0000000001", verified_evidence_types=()),
            SimpleNamespace(issuer_id="sec-cik-0000000002", verified_evidence_types=("INDUSTRY_CLASSIFICATION",)),
        )

        eligible, skipped = partition_clinical_review_issuers(rows)

        self.assertEqual(eligible, ())
        self.assertEqual(len(skipped), 2)

    def test_empty_batch_is_stable(self):
        self.assertEqual(partition_clinical_review_issuers(()), ((), ()))

    def test_clinical_review_rows_resolve_to_canonical_sec_issuer_records(self):
        issuer = Issuer(
            issuer_id="sec-cik-0000000001",
            legal_name="Example Therapeutics",
            domicile="US",
            listings=(Listing("EXM", "NASDAQ", "US", "USD", is_primary=True),),
        )
        lead = SimpleNamespace(
            issuer_id=issuer.issuer_id,
            verified_evidence_types=("PIPELINE_DISCLOSURE",),
        )
        sic_only = SimpleNamespace(
            issuer_id="sec-cik-0000000002",
            verified_evidence_types=("INDUSTRY_CLASSIFICATION",),
        )

        eligible, skipped = resolve_clinical_review_issuers(
            (lead, sic_only), {issuer.issuer_id: issuer}
        )

        self.assertEqual(eligible, (issuer,))
        self.assertIsInstance(eligible[0], Issuer)
        self.assertEqual(skipped, (sic_only,))


    def test_sec_universe_failure_writes_dated_failure_artifacts_and_returns_partial_exit(self):
        class BrokenSecUniverse:
            def __init__(self, user_agent):
                self.user_agent = user_agent

            def fetch_issuers(self):
                raise TimeoutError("response body must not be copied")

        with tempfile.TemporaryDirectory() as output_dir:
            with patch.dict(os.environ, {"SEC_USER_AGENT": "V36 test contact test@example.org"}):
                with patch("v36_sec_biotech_scan.SecEdgarAdapter", BrokenSecUniverse):
                    with patch.object(sys, "argv", [
                        "v36_sec_biotech_scan.py",
                        "--as-of", "2026-12-28",
                        "--output-dir", output_dir,
                    ]):
                        exit_code = main()

            json_path = Path(output_dir) / "v36_us_sec_biotech_2026-12-28.json"
            markdown_path = Path(output_dir) / "v36_us_sec_biotech_2026-12-28.md"
            self.assertEqual(exit_code, 2)
            self.assertTrue(json_path.is_file())
            self.assertTrue(markdown_path.is_file())
            report = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "PARTIAL_ANALYSIS")
            self.assertEqual(report["candidate_count"], 0)
            self.assertEqual(report["source_status"]["SEC"], "FAILED")
            self.assertEqual(report["source_status"]["SEC_SUBMISSIONS_DISCOVERY"], "FAILED")
            self.assertIn("TimeoutError", report["warnings"][0])
            self.assertNotIn("response body", report["warnings"][0])


if __name__ == "__main__":
    unittest.main()
