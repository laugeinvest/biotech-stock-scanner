import unittest

from v36.inline_xbrl import parse_inline_xbrl
from v36.inline_shares import select_shares_outstanding


class SharesOutstandingTests(unittest.TestCase):
    def _doc(self, fact_date="2026-11-12", dimensions="", cik="0001831868", value="12500000"):
        return parse_inline_xbrl(f"""
        <xbrli:context id="shares"><xbrli:entity>
          <xbrli:identifier scheme="http://www.sec.gov/CIK">{cik}</xbrli:identifier>
          <xbrli:segment>{dimensions}</xbrli:segment>
        </xbrli:entity><xbrli:period><xbrli:instant>{fact_date}</xbrli:instant></xbrli:period></xbrli:context>
        <xbrli:unit id="shares"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>
        <ix:nonFraction name="dei:EntityCommonStockSharesOutstanding"
          contextRef="shares" unitRef="shares" scale="0" decimals="0">{value}</ix:nonFraction>
        """)

    def test_selects_filing_level_basic_shares(self):
        result = select_shares_outstanding(self._doc(), "2026-11-12", expected_cik="1831868")
        self.assertEqual(result.shares, 12_500_000)
        self.assertEqual(result.fact_date, "2026-11-12")
        self.assertIn("BASIC_SHARES_NOT_FULLY_DILUTED", result.warnings)

    def test_rejects_wrong_issuer_cik(self):
        with self.assertRaises(LookupError):
            select_shares_outstanding(self._doc(cik="0000000001"), "2026-11-12", expected_cik="1831868")

    def test_rejects_dimensional_share_count(self):
        dims = '<xbrldi:explicitMember dimension="issuer:ClassAxis">issuer:ClassA</xbrldi:explicitMember>'
        with self.assertRaises(LookupError):
            select_shares_outstanding(self._doc(dimensions=dims), "2026-11-12")

    def test_rejects_stale_share_count(self):
        with self.assertRaises(LookupError):
            select_shares_outstanding(self._doc(fact_date="2026-01-01"), "2026-11-12")

    def test_accepts_recent_prior_date_with_warning(self):
        result = select_shares_outstanding(self._doc(fact_date="2026-10-30"), "2026-11-12")
        self.assertIn("SHARES_FACT_PRECEDES_FILING_DATE", result.warnings)

    def test_rejects_nonpositive_share_count(self):
        with self.assertRaises(LookupError):
            select_shares_outstanding(self._doc(value="0"), "2026-11-12")


if __name__ == "__main__":
    unittest.main()
