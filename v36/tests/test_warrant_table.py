import unittest

from v36.warrant_table import extract_warrant_balance_table


HTML = """
<table>
<tr><th></th><th>September 30, 2026</th><th></th><th>December 31, 2025</th></tr>
<tr><td>Liability Classified Warrants</td></tr>
<tr><td>Private Placement Warrants</td><td>22,952</td><td></td><td>22,952</td></tr>
<tr><td>PIPE Investor Warrants</td><td>2,000</td><td></td><td>2,000</td></tr>
<tr><td>Subtotal</td><td>24,952</td><td></td><td>24,952</td></tr>
<tr><td>Equity Classified Warrants</td></tr>
<tr><td>August 2025 Warrants</td><td>530,779</td><td></td><td>530,779</td></tr>
<tr><td>July 2025 Warrants</td><td>560,944</td><td></td><td>560,944</td></tr>
<tr><td>June 2025 Warrants</td><td>994,616</td><td></td><td>994,616</td></tr>
<tr><td>February 2025 Warrants</td><td>377,648</td><td></td><td>377,648</td></tr>
<tr><td>July 2024 Warrants</td><td>101,422</td><td></td><td>101,422</td></tr>
<tr><td>January 2024 Warrants</td><td>67,213</td><td></td><td>67,213</td></tr>
<tr><td>Public Stockholders’ Warrants</td><td>42,200</td><td></td><td>42,200</td></tr>
<tr><td>Legacy Warrants</td><td>150</td><td></td><td>150</td></tr>
<tr><td>Subtotal</td><td>2,674,972</td><td></td><td>2,674,972</td></tr>
<tr><td>Grand Total</td><td>2,699,924</td><td></td><td>2,699,924</td></tr>
</table>
"""


class WarrantBalanceTableTests(unittest.TestCase):
    def test_extracts_seastar_reported_warrant_balances(self):
        result = extract_warrant_balance_table(HTML)
        self.assertEqual(len(result.rows), 13)
        self.assertEqual(result.rows[-1].label, "Grand Total")
        self.assertEqual(result.rows[-1].current_quantity, 2699924)
        self.assertEqual(result.rows[-1].prior_quantity, 2699924)
        self.assertEqual(result.rows[0].label, "Liability Classified Warrants: Private Placement Warrants")
        self.assertEqual(result.rows[0].current_quantity, 22952)

    def test_missing_period_or_total_fails_closed(self):
        with self.assertRaises(LookupError):
            extract_warrant_balance_table("<table><tr><td>Warrants</td><td>10</td></tr></table>")


if __name__ == "__main__":
    unittest.main()
