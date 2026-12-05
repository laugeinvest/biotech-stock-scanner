import unittest

from v36.warrant_transaction_terms import extract_warrant_transaction_terms


URL = "https://www.sec.gov/Archives/edgar/data/1831868/example.htm"
HTML = """
<p>Note 15. Subsequent Events</p>
<h3>Warrant Exercises and Issuance of New Warrants</h3>
<p>On October 2, 2026, the Company entered into letter agreements with holders
of certain issued and outstanding common stock purchase warrants (the "Prior Warrants")
to purchase an aggregate of 854,002 shares of common stock, pursuant to which
the Holders exercised their Prior Warrants for cash at a reduced exercise price
equal to $3.866 per share. The gross proceeds to the Company from the exercise
of the Prior Warrants were approximately $3.3 million prior to deducting fees.</p>
<p>The Holders received new unregistered Series A common stock purchase warrants
(the "Series A Warrants") exercisable for up to an aggregate of 854,002 shares
of common stock and new unregistered Series B common stock purchase warrants
(the "Series B Warrants") exercisable for up to an aggregate of 854,002 shares.</p>
<p>The New Warrants are immediately exercisable and have an exercise price of
$3.616 per share. The Series A Warrants have a term of exercise equal to five
years from the Effective Date and the Series B Warrants have a term of exercise
equal to 18 months from Effective Date.</p>
<p>The Company has also issued to Wainwright warrants to purchase up to an
aggregate of 59,780 shares of common stock (the "PA Warrants"). The PA Warrants
are immediately exercisable, have a term of five years from the Effective Date,
and have an exercise price of $4.8325 per share.</p>
<p>Note 16. Other Matters</p>
"""


class WarrantTransactionTermsTests(unittest.TestCase):
    def test_extracts_seastar_subsequent_event_terms(self):
        result = extract_warrant_transaction_terms(HTML, source_url=URL)
        self.assertEqual(result.event_date, "October 2, 2026")
        self.assertEqual(result.prior_warrants_exercised, "854,002")
        self.assertEqual(result.prior_exercise_price, "$3.866")
        self.assertEqual(result.gross_proceeds, "$3.3 million")
        self.assertEqual(result.series_a_warrant_shares, "854,002")
        self.assertEqual(result.series_b_warrant_shares, "854,002")
        self.assertEqual(result.new_warrant_exercise_price, "$3.616")
        self.assertEqual(result.series_a_term, "five years from the Effective Date")
        self.assertEqual(result.series_b_term, "18 months from Effective Date")
        self.assertEqual(result.placement_agent_warrant_shares, "59,780")
        self.assertEqual(result.placement_agent_term, "five years from the Effective Date")
        self.assertEqual(result.placement_agent_exercise_price, "$4.8325")
        self.assertEqual(result.status, "EXPLICIT_NARRATIVE_TERMS_REQUIRES_EXHIBIT_REVIEW")

    def test_missing_section_fails_closed(self):
        with self.assertRaises(LookupError):
            extract_warrant_transaction_terms("<p>No such section.</p>", source_url=URL)

    def test_requires_https_source(self):
        with self.assertRaises(ValueError):
            extract_warrant_transaction_terms(HTML, source_url="http://sec.gov/filing")

    def test_rejects_empty_source(self):
        with self.assertRaises(ValueError):
            extract_warrant_transaction_terms("", source_url=URL)


if __name__ == "__main__":
    unittest.main()
