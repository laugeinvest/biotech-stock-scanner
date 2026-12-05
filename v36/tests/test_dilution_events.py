import unittest

from v36.dilution_events import find_financing_language_candidates


class FinancingLanguageCandidateTests(unittest.TestCase):
    def test_detects_atm_warrant_and_convertible_language(self):
        html = """
        <html><body>
        The company entered into an at-the-market offering sales agreement.
        It also issued pre-funded warrants to investors.
        Outstanding convertible notes may be converted into common stock.
        </body></html>
        """
        results = find_financing_language_candidates(html)
        categories = {item.category for item in results}
        self.assertIn("ATM_OR_EQUITY_DISTRIBUTION", categories)
        self.assertIn("WARRANTS", categories)
        self.assertIn("CONVERTIBLE_SECURITIES", categories)
        self.assertTrue(all(item.review_required for item in results))
        self.assertTrue(all(item.status == "FILING_LANGUAGE_CANDIDATE_NOT_VERIFIED_INSTRUMENT" for item in results))

    def test_ignores_script_text(self):
        html = "<html><script>reverse stock split</script><body>No financing described.</body></html>"
        self.assertEqual(find_financing_language_candidates(html), ())

    def test_caps_results_per_category(self):
        html = "<p>warrant warrant warrant warrant warrant warrant warrant</p>"
        results = find_financing_language_candidates(html, max_per_category=2)
        warrant_hits = [item for item in results if item.category == "WARRANTS"]
        self.assertLessEqual(len(warrant_hits), 2)

    def test_rejects_empty_document(self):
        with self.assertRaises(ValueError):
            find_financing_language_candidates("")


if __name__ == "__main__":
    unittest.main()
