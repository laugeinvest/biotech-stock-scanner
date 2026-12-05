import unittest
from datetime import date

from v36.warrant_rollforward import WarrantMovement, reconcile_warrant_series


URL = "https://www.sec.gov/Archives/edgar/data/example/filing.htm"


def movement(event_id, kind, quantity, day):
    return WarrantMovement(
        event_id=event_id,
        series_id="SERIES_A",
        movement_type=kind,
        quantity=quantity,
        event_date=date.fromisoformat(day),
        source_url=URL,
    )


class WarrantRollforwardTests(unittest.TestCase):
    def test_reconciles_opening_issuance_exercise_expiry_and_closing(self):
        rows = [
            movement("open", "OPENING_BALANCE", 1000, "2026-01-01"),
            movement("issue", "ISSUED", 300, "2026-02-01"),
            movement("exercise", "EXERCISED", 200, "2026-03-01"),
            movement("expire", "EXPIRED", 50, "2026-04-01"),
            movement("cancel", "CANCELLED", 25, "2026-05-01"),
            movement("close", "CLOSING_BALANCE", 1025, "2026-06-30"),
        ]
        result = reconcile_warrant_series("SERIES_A", rows)
        self.assertTrue(result.reconciled)
        self.assertEqual(result.calculated_closing_balance, 1025)
        self.assertEqual(result.variance, 0)

    def test_flags_closing_balance_mismatch(self):
        rows = [
            movement("open", "OPENING_BALANCE", 1000, "2026-01-01"),
            movement("exercise", "EXERCISED", 100, "2026-02-01"),
            movement("close", "CLOSING_BALANCE", 950, "2026-03-01"),
        ]
        result = reconcile_warrant_series("SERIES_A", rows)
        self.assertFalse(result.reconciled)
        self.assertEqual(result.variance, 50)
        self.assertIn("REPORTED_CLOSING_BALANCE_MISMATCH", result.unresolved_reasons)

    def test_missing_opening_balance_fails_closed(self):
        rows = [movement("close", "CLOSING_BALANCE", 10, "2026-03-01")]
        result = reconcile_warrant_series("SERIES_A", rows)
        self.assertFalse(result.reconciled)
        self.assertIsNone(result.calculated_closing_balance)
        self.assertIn("REQUIRES_EXACTLY_ONE_OPENING_BALANCE", result.unresolved_reasons)

    def test_duplicate_event_id_fails_closed(self):
        rows = [
            movement("same", "OPENING_BALANCE", 100, "2026-01-01"),
            movement("same", "CLOSING_BALANCE", 100, "2026-02-01"),
        ]
        result = reconcile_warrant_series("SERIES_A", rows)
        self.assertFalse(result.reconciled)
        self.assertIn("DUPLICATE_EVENT_ID", result.unresolved_reasons)

    def test_rejects_negative_quantity(self):
        rows = [
            movement("open", "OPENING_BALANCE", 100, "2026-01-01"),
            movement("issue", "ISSUED", -1, "2026-02-01"),
            movement("close", "CLOSING_BALANCE", 100, "2026-03-01"),
        ]
        result = reconcile_warrant_series("SERIES_A", rows)
        self.assertFalse(result.reconciled)
        self.assertIn("INVALID_QUANTITY", result.unresolved_reasons)

    def test_unrelated_series_is_ignored(self):
        rows = [
            movement("open", "OPENING_BALANCE", 100, "2026-01-01"),
            movement("close", "CLOSING_BALANCE", 100, "2026-03-01"),
            WarrantMovement("other", "SERIES_B", "ISSUED", 500, date(2026, 2, 1), URL),
        ]
        result = reconcile_warrant_series("SERIES_A", rows)
        self.assertTrue(result.reconciled)
        self.assertEqual(result.issued, 0)


if __name__ == "__main__":
    unittest.main()
