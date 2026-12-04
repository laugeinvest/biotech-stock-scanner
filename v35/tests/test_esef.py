import unittest
from io import BytesIO
from zipfile import ZipFile
from v35.sources.esef import parse_esef_xhtml, parse_esef_package, ESEFParseError

DOC = b'''<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"
 xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
 xmlns:xbrli="http://www.xbrl.org/2003/instance">
 <body><ix:header><ix:resources>
  <xbrli:context id="FY"><xbrli:entity><xbrli:identifier scheme="urn:test">123</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
  <xbrli:unit id="EUR"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>
 </ix:resources></ix:header>
 <ix:nonFraction name="ifrs-full:Revenue" contextRef="FY" unitRef="EUR" scale="6" decimals="-3">12.5</ix:nonFraction>
 <ix:nonNumeric name="ifrs-full:EntityName" contextRef="FY">Example SE</ix:nonNumeric>
 </body></html>'''

class ESEFParserTest(unittest.TestCase):
    def test_extracts_scaled_numeric_and_text_facts(self):
        result = parse_esef_xhtml(DOC)
        self.assertEqual(result["fact_count"], 2)
        self.assertEqual(result["numeric_fact_count"], 1)
        numeric = result["facts"][0]
        self.assertEqual(numeric["numeric_value"], "12500000.0")
        self.assertEqual(numeric["unit_ref"], "EUR")
        self.assertEqual(result["parser_status"], "PARSED_XML_FACTS_NOT_YET_SEMANTICALLY_MAPPED")

    def test_follows_inline_xbrl_continuation_chain(self):
        document = DOC.replace(
            b'<ix:nonNumeric name="ifrs-full:EntityName" contextRef="FY">Example SE</ix:nonNumeric>',
            b'<ix:nonNumeric name="ifrs-full:EntityName" contextRef="FY" continuedAt="c1">Example </ix:nonNumeric>'
            b'<ix:continuation id="c1">Bio SE</ix:continuation>'
        )
        result = parse_esef_xhtml(document)
        self.assertEqual(result["facts"][1]["raw_value"], "Example Bio SE")

    def test_parses_xhtml_from_esef_zip_package(self):
        buffer = BytesIO()
        with ZipFile(buffer, "w") as archive:
            archive.writestr("reports/annual-report.xhtml", DOC)
            archive.writestr("META-INF/reportPackage.json", "{}")
        result = parse_esef_package(buffer.getvalue())
        self.assertEqual(result["report_count"], 1)
        self.assertEqual(result["reports"][0]["fact_count"], 2)

    def test_rejects_zip_without_xhtml(self):
        buffer = BytesIO()
        with ZipFile(buffer, "w") as archive:
            archive.writestr("readme.txt", "not a report")
        with self.assertRaises(ESEFParseError):
            parse_esef_package(buffer.getvalue())

    def test_rejects_malformed_xhtml(self):
        with self.assertRaises(ESEFParseError):
            parse_esef_xhtml(b"<html><")

if __name__ == "__main__": unittest.main()
