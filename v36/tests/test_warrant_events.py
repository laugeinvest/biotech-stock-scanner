import unittest

from v36.warrant_events import find_warrant_event_candidates


URL = "https://www.sec.gov/Archives/edgar/data/1831868/example.htm"


class WarrantEventCandidateTests(unittest.TestCase):
    def test_detects_exercise_with_nearby_quantity(self):
        rows = find_warrant_event_candidates(
            "<p>On October 2, 2026, 854,002 warrants were exercised.</p>",
            source_url=URL,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].event_type, "EXERCISED")
        self.assertEqual(rows[0].quantity_text, "854,002")
        self.assertEqual(rows[0].status, "CANDIDATE_REQUIRES_PRIMARY_EXHIBIT_REVIEW")

    def test_detects_new_warrant_issuance(self):
        rows = find_warrant_event_candidates(
            "<p>The company issued 59,780 warrants to the placement agent.</p>",
            source_url=URL,
        )
        self.assertTrue(any(row.event_type == "ISSUED" for row in rows))

    def test_detects_expiration_without_inventing_quantity(self):
        rows = find_warrant_event_candidates(
            "<p>The remaining warrants expired during the quarter.</p>",
            source_url=URL,
        )
        self.assertEqual(rows[0].event_type, "EXPIRED")
        self.assertIsNone(rows[0].quantity_text)

    def test_requires_https_source(self):
        with self.assertRaises(ValueError):
            find_warrant_event_candidates("Warrants were exercised.", source_url="http://sec.gov/a")

    def test_rejects_empty_source(self):
        with self.assertRaises(ValueError):
            find_warrant_event_candidates("", source_url=URL)

    def test_distant_quantity_is_not_attached(self):
        text = "854,002 common shares outstanding. " + ("General narrative. " * 40) + "Warrants were exercised."
        rows = find_warrant_event_candidates(text, source_url=URL, context_chars=100)
        self.assertTrue(rows)
        self.assertTrue(all(row.quantity_text is None for row in rows if row.event_type == "EXERCISED"))


    def test_extracts_share_count_near_warrant_exercise(self):
        rows = find_warrant_event_candidates(
            "<p>Holders exercised their Prior Warrants to purchase an aggregate of 854,002 shares of common stock.</p>",
            source_url=URL,
        )
        self.assertTrue(any(row.event_type == "EXERCISED" and row.quantity_text == "854,002" for row in rows))

    def test_marks_explicitly_negated_event(self):
        rows = find_warrant_event_candidates(
            "<p>There were no new warrants issued, or existing warrants exercised.</p>",
            source_url=URL,
        )
        exercised = [row for row in rows if row.event_type == "EXERCISED"]
        self.assertTrue(exercised)
        self.assertEqual(exercised[0].polarity, "NEGATED")

    def test_marks_hypothetical_exercise(self):
        rows = find_warrant_event_candidates(
            "<p>If exercised, the warrants could result in additional shares.</p>",
            source_url=URL,
        )
        exercised = [row for row in rows if row.event_type == "EXERCISED"]
        self.assertTrue(exercised)
        self.assertEqual(exercised[0].polarity, "HYPOTHETICAL")


if __name__ == "__main__":
    unittest.main()
