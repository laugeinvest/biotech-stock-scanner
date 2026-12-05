import unittest

from v36.financing_terms import extract_financing_term_clues


class FinancingTermClueTests(unittest.TestCase):
    def test_extracts_atm_capacity_and_lifecycle_words(self):
        text = """
        At-The-Market Offering. The company entered into an ATM Agreement.
        There is $55.9 million remaining for future offerings under the program.
        The agreement may be suspended or terminated by notice.
        """
        clues = extract_financing_term_clues(text)
        atm = [item for item in clues if item.category == "ATM"]
        self.assertTrue(atm)
        self.assertTrue(any(item.amount_text and "55.9 million" in item.amount_text for item in atm))
        self.assertTrue(any(item.amount_qualifier == "remaining for future offerings" for item in atm))
        self.assertTrue(any("remaining for future offerings" in item.lifecycle_clues for item in atm))
        self.assertTrue(all(item.status == "REQUIRES_PRIMARY_EXHIBIT_AND_SUBSEQUENT_FILING_REVIEW" for item in atm))

    def test_does_not_attach_distant_unrelated_amount_to_financing_anchor(self):
        text = (
            "ATM Agreement was entered into. "
            + ("General business discussion. " * 80)
            + "The company reported $900.0 million in total assets."
        )
        clues = extract_financing_term_clues(text, window_chars=200)
        atm = [item for item in clues if item.category == "ATM"]
        self.assertTrue(atm)
        self.assertTrue(all(item.amount_text is None for item in atm))

    def test_detects_termination_but_does_not_assert_current_status(self):
        text = "The sales agreement was terminated effective November 4, 2026."
        clues = extract_financing_term_clues(text)
        self.assertTrue(clues)
        self.assertIn("terminated", clues[0].lifecycle_clues)
        self.assertIn("REQUIRES_PRIMARY_EXHIBIT", clues[0].status)

    def test_script_text_is_ignored(self):
        html = "<html><script>ATM Agreement $99 million</script><body>No event.</body></html>"
        self.assertEqual(extract_financing_term_clues(html), ())

    def test_empty_input_rejected(self):
        with self.assertRaises(ValueError):
            extract_financing_term_clues("")


if __name__ == "__main__":
    unittest.main()
