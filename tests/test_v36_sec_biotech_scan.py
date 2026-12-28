import unittest
from types import SimpleNamespace

from v36_sec_biotech_scan import partition_clinical_review_issuers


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


if __name__ == "__main__":
    unittest.main()
