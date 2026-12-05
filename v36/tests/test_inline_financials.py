import unittest

from v36.inline_xbrl import parse_inline_xbrl
from v36.inline_financials import select_cash_and_operating_flow


class InlineFinancialSelectionTests(unittest.TestCase):
    def _document(self, cash_unit="usd", dimensions="", extra_cash=""):
        html = f"""
        <xbrli:context id="cash"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0001831868</xbrli:identifier>
          <xbrli:segment>{dimensions}</xbrli:segment>
        </xbrli:entity><xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period></xbrli:context>
        <xbrli:context id="flow"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0001831868</xbrli:identifier></xbrli:entity>
          <xbrli:period><xbrli:startDate>2026-01-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
        <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
        <ix:nonFraction name="us-gaap:Cash" contextRef="cash" unitRef="{cash_unit}" scale="0">3989000</ix:nonFraction>
        {extra_cash}
        <ix:nonFraction name="us-gaap:RestrictedCashNoncurrent" contextRef="cash" unitRef="usd" scale="0">500000</ix:nonFraction>
        <ix:nonFraction name="us-gaap:NetCashProvidedByUsedInOperatingActivities" contextRef="flow" unitRef="usd" scale="0">(9128000)</ix:nonFraction>
        """
        return parse_inline_xbrl(html)

    def test_selects_usd_cash_and_ytd_operating_flow_excludes_restricted_cash(self):
        result = select_cash_and_operating_flow(self._document(), "2026-09-30")
        self.assertEqual(result.cash_value, 3989000)
        self.assertEqual(result.cash_currency, "USD")
        self.assertEqual(result.restricted_cash_value, 500000)
        self.assertEqual(result.operating_cash_flow_value, -9128000)
        self.assertEqual(result.operating_period_months, 9)
        self.assertAlmostEqual(result.estimated_runway_months, 3.93, places=2)
        self.assertEqual(result.runway_status, "HISTORICAL_RUN_RATE_ESTIMATE_NOT_FORECAST")
        self.assertIn("RUNWAY_USES_REPORTED_PERIOD_AVERAGE_BURN", result.warnings)

    def test_rejects_segment_only_cash_fact(self):
        segment = '<xbrldi:explicitMember dimension="issuer:SegmentAxis">issuer:ResearchMember</xbrldi:explicitMember>'
        doc = self._document(dimensions=segment)
        with self.assertRaises(LookupError):
            select_cash_and_operating_flow(doc, "2026-09-30")

    def test_rejects_non_usd_cash_unit(self):
        doc = self._document(cash_unit="eur")
        with self.assertRaises(LookupError):
            select_cash_and_operating_flow(doc, "2026-09-30")

    def test_restricted_cash_duplicate_uses_highest_precision(self):
        html = """
        <xbrli:context id="cash"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0001831868</xbrli:identifier></xbrli:entity>
          <xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period></xbrli:context>
        <xbrli:context id="flow"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0001831868</xbrli:identifier></xbrli:entity>
          <xbrli:period><xbrli:startDate>2026-01-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
        <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
        <ix:nonFraction name="us-gaap:Cash" contextRef="cash" unitRef="usd" scale="0" decimals="0">3989000</ix:nonFraction>
        <ix:nonFraction name="us-gaap:RestrictedCashNoncurrent" contextRef="cash" unitRef="usd" scale="3" decimals="-3">835</ix:nonFraction>
        <ix:nonFraction name="us-gaap:RestrictedCashNoncurrent" contextRef="cash" unitRef="usd" scale="6" decimals="-6">0.835</ix:nonFraction>
        <ix:nonFraction name="us-gaap:NetCashProvidedByUsedInOperatingActivities" contextRef="flow" unitRef="usd" scale="0">(9128000)</ix:nonFraction>
        """
        result = select_cash_and_operating_flow(parse_inline_xbrl(html), "2026-09-30")
        self.assertEqual(result.restricted_cash_value, 835000)

    def test_prefers_more_precise_duplicate_fact_in_same_context(self):
        html = """
        <xbrli:context id="cash"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0001831868</xbrli:identifier></xbrli:entity>
          <xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period></xbrli:context>
        <xbrli:context id="flow"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0001831868</xbrli:identifier></xbrli:entity>
          <xbrli:period><xbrli:startDate>2026-01-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period></xbrli:context>
        <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
        <ix:nonFraction name="us-gaap:Cash" contextRef="cash" unitRef="usd" scale="3" decimals="-3">3,989</ix:nonFraction>
        <ix:nonFraction name="us-gaap:Cash" contextRef="cash" unitRef="usd" scale="6" decimals="-6">4</ix:nonFraction>
        <ix:nonFraction name="us-gaap:NetCashProvidedByUsedInOperatingActivities" contextRef="flow" unitRef="usd" scale="0">(9128000)</ix:nonFraction>
        """
        result = select_cash_and_operating_flow(parse_inline_xbrl(html), "2026-09-30")
        self.assertEqual(result.cash_value, 3989000)

    def test_requires_matching_report_date(self):
        with self.assertRaises(LookupError):
            select_cash_and_operating_flow(self._document(), "2026-06-30")


if __name__ == "__main__":
    unittest.main()
