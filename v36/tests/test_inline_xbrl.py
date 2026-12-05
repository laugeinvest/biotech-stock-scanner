import unittest

from v36.inline_xbrl import parse_inline_xbrl


class InlineXbrlParserTests(unittest.TestCase):
    def test_extracts_scaled_numeric_fact_and_context(self):
        html = """
        <html><body>
          <xbrli:context id="c1"><xbrli:entity><xbrli:identifier scheme="https://sec.gov/CIK">1831868</xbrli:identifier></xbrli:entity>
          <xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period></xbrli:context>
          <xbrli:unit id="u1"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
          <ix:nonFraction name="us-gaap:CashAndCashEquivalentsAtCarryingValue" contextRef="c1" unitRef="u1" scale="6" decimals="-6">5,296</ix:nonFraction>
        </body></html>
        """
        result = parse_inline_xbrl(html)
        self.assertEqual(len(result.facts), 1)
        self.assertEqual(result.facts[0].value, 5296000000)
        self.assertEqual(result.facts[0].context_ref, "c1")
        self.assertEqual(result.contexts["c1"].instant, "2026-09-30")
        self.assertEqual(result.units["u1"], "iso4217:USD")

    def test_applies_negative_sign_and_parentheses(self):
        html = '<ix:nonfraction name="us-gaap:OperatingCashFlow" contextref="q" unitref="usd" scale="3">(2,654)</ix:nonfraction>'
        result = parse_inline_xbrl(html)
        self.assertEqual(result.facts[0].value, -2654000)

    def test_retains_custom_taxonomy_names_and_text_facts(self):
        html = '<ix:nonNumeric name="seastar:CashAndRestrictedCash" contextRef="c" continuedAt="cont1">cash total</ix:nonNumeric><ix:continuation id="cont1"> plus equivalents</ix:continuation>'
        result = parse_inline_xbrl(html)
        self.assertEqual(result.facts[0].name, "seastar:CashAndRestrictedCash")
        self.assertEqual(result.facts[0].continued_at, "cont1")
        self.assertEqual(result.continuation_count, 1)
        self.assertEqual(result.facts[0].value, "cash total plus equivalents")

    def test_resolves_chained_continuations(self):
        html = (
            '<ix:nonNumeric name="issuer:Description" contextRef="c" continuedAt="a">first</ix:nonNumeric>'
            '<ix:continuation id="a" continuedAt="b"> second</ix:continuation>'
            '<ix:continuation id="b"> third</ix:continuation>'
        )
        result = parse_inline_xbrl(html)
        self.assertEqual(result.facts[0].value, "first second third")
        self.assertNotIn("UNRESOLVED_OR_CYCLIC_CONTINUATION", result.warnings)

    def test_flags_missing_continuation_instead_of_silently_claiming_complete(self):
        html = '<ix:nonNumeric name="issuer:Description" contextRef="c" continuedAt="missing">partial</ix:nonNumeric>'
        result = parse_inline_xbrl(html)
        self.assertEqual(result.facts[0].value, "partial")
        self.assertIn("UNRESOLVED_OR_CYCLIC_CONTINUATION", result.warnings)

    def test_extracts_explicit_context_dimensions(self):
        html = """
        <xbrli:context id="segment">
          <xbrli:entity><xbrli:identifier scheme="https://sec.gov/CIK">1831868</xbrli:identifier>
          <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementBusinessSegmentsAxis">issuer:ResearchSegmentMember</xbrldi:explicitMember></xbrli:segment>
          </xbrli:entity>
          <xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period>
        </xbrli:context>
        """
        result = parse_inline_xbrl(html)
        self.assertEqual(
            result.contexts["segment"].dimensions,
            (("us-gaap:StatementBusinessSegmentsAxis", "issuer:ResearchSegmentMember"),),
        )

    def test_rejects_empty_document(self):
        with self.assertRaises(ValueError):
            parse_inline_xbrl("  ")


if __name__ == "__main__":
    unittest.main()
