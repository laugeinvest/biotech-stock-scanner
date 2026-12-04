import unittest

from v36.classification import SectorSignal, classify_issuer


def signal(kind, source="registry-a", url="https://example.org/evidence"):
    return SectorSignal(
        kind=kind,
        source_name="Example source",
        source_url=url,
        independent_source=source,
        detail="Evidence recorded for test",
    )


class GlobalClassificationTests(unittest.TestCase):
    def test_single_direct_signal_is_candidate_not_verified(self):
        result = classify_issuer([signal("clinical_pipeline")])
        self.assertEqual(result.category, "BIOTECH_CANDIDATE")
        self.assertEqual(result.confidence_band, "MEDIUM")
        self.assertTrue(result.requires_human_review)

    def test_two_independent_direct_sources_raise_confidence_band(self):
        result = classify_issuer([
            signal("clinical_pipeline", "clinical-registry"),
            signal("biologic_or_drug_product", "issuer-filing"),
        ])
        self.assertEqual(result.category, "BIOTECH_CANDIDATE")
        self.assertEqual(result.confidence_band, "HIGH")

    def test_indirect_signals_need_two_independent_sources(self):
        one = classify_issuer([signal("biopharma_industry_code", "registry-a")])
        two = classify_issuer([
            signal("biopharma_industry_code", "registry-a"),
            signal("biotech_business_description", "issuer-report"),
        ])
        self.assertEqual(one.category, "REVIEW")
        self.assertEqual(two.category, "BIOTECH_CANDIDATE")

    def test_duplicate_source_does_not_inflate_evidence(self):
        result = classify_issuer([
            signal("biopharma_industry_code", "same-source"),
            signal("biopharma_industry_code", "same-source"),
        ])
        self.assertEqual(result.category, "REVIEW")
        self.assertEqual(len(result.rejected_signals), 1)

    def test_medtech_is_not_core_biotech(self):
        result = classify_issuer([signal("medical_device_industry_code")])
        self.assertEqual(result.category, "MEDTECH_ADJACENT")

    def test_conflicting_primary_business_requires_review(self):
        result = classify_issuer([
            signal("clinical_pipeline", "trial-registry"),
            signal("primary_business_outside_biotech", "annual-report"),
        ])
        self.assertEqual(result.category, "REVIEW_CONFLICT")

    def test_ticker_or_company_name_is_not_an_input(self):
        result = classify_issuer([])
        self.assertEqual(result.category, "UNCLASSIFIED")

    def test_insecure_or_incomplete_provenance_is_rejected(self):
        result = classify_issuer([
            signal("clinical_pipeline", url="http://example.org/evidence")
        ])
        self.assertEqual(result.category, "UNCLASSIFIED")
        self.assertEqual(len(result.rejected_signals), 1)


if __name__ == "__main__":
    unittest.main()
