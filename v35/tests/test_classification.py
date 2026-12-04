import unittest

from v35.classification import classify_sec_sic


class SecSicClassificationTests(unittest.TestCase):
    def test_biological_products_are_biopharma_candidates(self):
        result = classify_sec_sic("2836")
        self.assertEqual(result.category, "BIOPHARMA_CANDIDATE")
        self.assertTrue(result.requires_review)

    def test_pharma_is_candidate_not_confirmed_biotech(self):
        result = classify_sec_sic(2834, "Pharmaceutical Preparations")
        self.assertEqual(result.category, "BIOPHARMA_CANDIDATE")
        self.assertIn("verify", result.rationale.lower())

    def test_biological_research_is_separate_candidate(self):
        self.assertEqual(classify_sec_sic("8731").category, "BIO_RESEARCH_CANDIDATE")

    def test_medical_devices_are_adjacent_not_core_biotech(self):
        self.assertEqual(classify_sec_sic("3841").category, "MEDTECH_ADJACENT")

    def test_unknown_sic_is_not_guessed(self):
        self.assertEqual(classify_sec_sic("9999").category, "UNCLASSIFIED")


if __name__ == "__main__":
    unittest.main()
