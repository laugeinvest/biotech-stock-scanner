import unittest

from v36.inline_shares import SelectedSharesOutstanding
from v36.share_history import compare_share_counts


class ShareHistoryTests(unittest.TestCase):
    def item(self, shares, fact_date):
        return SelectedSharesOutstanding(
            shares=shares,
            concept="dei:EntityCommonStockSharesOutstanding",
            fact_date=fact_date,
            status="SELECTED_REQUIRES_CAP_TABLE_RECONCILIATION",
            warnings=("BASIC_SHARES_NOT_FULLY_DILUTED",),
        )

    def test_computes_observed_change_without_attributing_cause(self):
        result = compare_share_counts(self.item(10_000_000, "2026-08-01"),
                                      self.item(11_000_000, "2026-11-01"))
        self.assertEqual(result.absolute_change, 1_000_000)
        self.assertAlmostEqual(result.percentage_change, 10.0)
        self.assertEqual(result.status, "OBSERVED_CHANGE_CAUSE_NOT_ATTRIBUTED")

    def test_rejects_non_chronological_observations(self):
        with self.assertRaises(ValueError):
            compare_share_counts(self.item(10_000_000, "2026-11-01"),
                                 self.item(11_000_000, "2026-08-01"))

    def test_rejects_nonpositive_counts(self):
        with self.assertRaises(ValueError):
            compare_share_counts(self.item(0, "2026-08-01"),
                                 self.item(11_000_000, "2026-11-01"))


if __name__ == "__main__":
    unittest.main()
