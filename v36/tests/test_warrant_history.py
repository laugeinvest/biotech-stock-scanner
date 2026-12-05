import unittest

from v36.warrant_table import WarrantBalanceRow, WarrantBalanceTable
from v36.warrant_history import compare_warrant_tables


def table(period, count, label="Equity Classified Warrants: Series A Warrants"):
    return WarrantBalanceTable(
        current_period=period,
        prior_period="December 31, 2025",
        rows=(
            WarrantBalanceRow(label, period, count, "December 31, 2025", count),
            WarrantBalanceRow("Grand Total", period, count, "December 31, 2025", count),
        ),
    )


class WarrantHistoryTests(unittest.TestCase):
    def test_observes_increase_without_attributing_cause(self):
        result = compare_warrant_tables(
            table("December 31, 2025", 100),
            table("September 30, 2026", 125),
        )
        self.assertEqual(result.changes[0].absolute_change, 25)
        self.assertEqual(result.changes[0].percentage_change, 25.0)
        self.assertEqual(
            result.changes[0].status,
            "OBSERVED_BALANCE_CHANGE_CAUSE_NOT_ATTRIBUTED",
        )

    def test_observes_decrease(self):
        result = compare_warrant_tables(
            table("December 31, 2025", 200),
            table("September 30, 2026", 150),
        )
        self.assertEqual(result.changes[0].absolute_change, -50)

    def test_zero_prior_balance_has_no_percentage(self):
        result = compare_warrant_tables(
            table("December 31, 2025", 0),
            table("September 30, 2026", 10),
        )
        self.assertIsNone(result.changes[0].percentage_change)

    def test_rejects_reversed_periods(self):
        with self.assertRaises(ValueError):
            compare_warrant_tables(
                table("December 31, 2026", 100),
                table("September 30, 2026", 100),
            )

    def test_reports_unmatched_series_labels(self):
        result = compare_warrant_tables(
            table("December 31, 2025", 100, "Series A Warrants"),
            table("September 30, 2026", 100, "Series B Warrants"),
        )
        self.assertEqual(result.unmatched_prior_labels, ("series a warrants",))
        self.assertEqual(result.unmatched_current_labels, ("series b warrants",))


if __name__ == "__main__":
    unittest.main()
