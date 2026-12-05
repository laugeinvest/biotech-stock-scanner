from datetime import datetime,timezone
import pytest
from v36.edinet_xbrl import parse_edinet_xbrl_members

NOW=datetime(2026,12,5,tzinfo=timezone.utc)
XML=b'''<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL" xmlns:ifrs="https://xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full"><xbrli:context id="c"><xbrli:entity/><xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context><ix:nonFraction name="ifrs:CashAndCashEquivalents" contextRef="c">100</ix:nonFraction></xbrli:xbrl>'''

def test_edinet_member_parser_returns_namespace_preserving_facts():
    result=parse_edinet_xbrl_members({"PublicDoc/report.xbrl":XML},"S100TEST",NOW)
    assert len(result)==1
    assert result[0].facts[0].concept.endswith("#CashAndCashEquivalents")
    assert "S100TEST#PublicDoc/report.xbrl" in result[0].facts[0].source_url

def test_edinet_member_parser_ignores_non_xml_members():
    with pytest.raises(ValueError):
        parse_edinet_xbrl_members({"readme.txt":b"ignore"},"S100TEST",NOW)

def test_edinet_member_parser_rejects_non_byte_payloads():
    with pytest.raises(ValueError):
        parse_edinet_xbrl_members({"report.xbrl":"<x/>"},"S100TEST",NOW)
