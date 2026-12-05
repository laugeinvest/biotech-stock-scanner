from datetime import datetime,timezone
from decimal import Decimal
import pytest
from v36.xbrl_parser import parse_xbrl_document

NOW=datetime(2026,12,5,tzinfo=timezone.utc)
XML='''<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL" xmlns:ifrs="https://xbrl.ifrs.org/taxonomy/2024-03-27/ifrs-full">
<xbrli:context id="c1"><xbrli:entity/><xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context>
<xbrli:unit id="u1"><xbrli:measure>iso4217:EUR</xbrli:measure></xbrli:unit>
<ix:nonFraction name="ifrs:CashAndCashEquivalents" contextRef="c1" unitRef="u1" scale="3" sign="-" decimals="-3">1,250</ix:nonFraction>
<ix:nonNumeric name="ifrs:EntityName" contextRef="c1">Example</ix:nonNumeric>
</xbrli:xbrl>'''

def test_parse_inline_xbrl_preserves_namespace_context_unit_and_scale():
    result=parse_xbrl_document(XML,"https://example.com/report",NOW)
    numeric=result.facts[0]
    assert numeric.numeric_value==Decimal("1250")
    assert numeric.sign=="-" and numeric.scale==3
    assert numeric.concept.startswith("http")
    assert result.units["u1"]=="iso4217:EUR"
    assert "c1" in result.contexts

def test_missing_context_is_reported_not_invented():
    result=parse_xbrl_document('''<xbrl xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"><ix:nonFraction name="a" contextRef="missing">5</ix:nonFraction></xbrl>''',"https://example.com/x")
    assert any("missing context" in x.lower() for x in result.warnings)

def test_rejects_doctype_entity_and_oversized_xml():
    for payload in ['<!DOCTYPE x [<!ENTITY a "b">]><x/>',"<x/>"*100]:
        with pytest.raises(ValueError):
            parse_xbrl_document(payload,"https://example.com/x",max_bytes=50)

def test_rejects_http_source_and_naive_timestamp():
    with pytest.raises(ValueError):
        parse_xbrl_document("<x/>","http://example.com")
    with pytest.raises(ValueError):
        parse_xbrl_document("<x/>","https://example.com",datetime(2026,1,1))


def test_parsed_inline_xbrl_adapts_to_esef_metrics():
    from v36.xbrl_parser import to_esef_document
    from v36.esef_metrics import select_esef_metric_candidates
    document=parse_xbrl_document(XML,"https://example.com/report",NOW)
    esef=to_esef_document(document,"https://example.com/report")
    candidates=select_esef_metric_candidates(esef,"cash")
    assert len(candidates)==1
    assert candidates[0].value==Decimal("-1250000")


def test_parses_traditional_xbrl_instance_numeric_facts():
    xml='''<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:us="https://example.com/us-gaap"><xbrli:context id="c"><xbrli:entity/><xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context><xbrli:unit id="u"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit><us:CashAndCashEquivalents contextRef="c" unitRef="u" decimals="-3">1234</us:CashAndCashEquivalents></xbrli:xbrl>'''
    result=parse_xbrl_document(xml,"https://example.com/x",NOW)
    assert len(result.facts)==1
    assert result.facts[0].concept.endswith("#CashAndCashEquivalents")
    assert result.facts[0].numeric_value==Decimal("1234")


def test_ignores_non_fact_document_structure_without_false_warnings():
    xml='''<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:us="https://example.com/us"><xbrli:context id="c"><xbrli:entity/><xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context><xbrli:unit id="u"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit><us:Cash contextRef="c" unitRef="u">100</us:Cash><link:footnote xmlns:link="http://www.xbrl.org/2003/linkbase" contextRef="c">Not a financial fact</link:footnote></xbrli:xbrl>'''
    result=parse_xbrl_document(xml,"https://example.com/x",NOW)
    assert len(result.facts)==1
    assert not any("without contextRef" in warning for warning in result.warnings)


def test_inline_exclude_is_removed_but_surrounding_text_is_preserved():
    xml='''<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL" xmlns:us="https://example.com/us"><xbrli:context id="c"><xbrli:entity/><xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context><xbrli:unit id="u"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit><ix:nonFraction name="us:Cash" contextRef="c" unitRef="u">1<ix:exclude>ignored</ix:exclude>23</ix:nonFraction></xbrli:xbrl>'''
    result=parse_xbrl_document(xml,"https://example.com/x",NOW)
    assert len(result.facts)==1
    assert result.facts[0].raw_value=="123"
    assert result.facts[0].numeric_value==Decimal("123")


def test_inline_fraction_is_not_misclassified_as_numeric_fact():
    xml='''<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"><xbrli:context id="c"><xbrli:entity/><xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context><ix:fraction name="ex:Ratio" contextRef="c"><ix:numerator>1</ix:numerator><ix:denominator>2</ix:denominator></ix:fraction></xbrli:xbrl>'''
    result=parse_xbrl_document(xml,"https://example.com/x",NOW)
    assert result.facts==()
    assert any("fraction" in warning.lower() for warning in result.warnings)

def test_rejects_utf16_doctype_entity_declarations():
    payload='''<?xml version="1.0" encoding="UTF-16"?>
    <!DOCTYPE x [<!ENTITY expansion "unsafe">]>
    <x>&expansion;</x>'''.encode("utf-16")
    with pytest.raises(ValueError, match="DTD and entity"):
        parse_xbrl_document(payload, "https://example.com/x")


def test_max_bytes_must_be_a_positive_integer():
    for limit in (0, -1, 1.5, True):
        with pytest.raises(ValueError, match="max_bytes"):
            parse_xbrl_document("<x/>", "https://example.com/x", max_bytes=limit)


def test_rejects_non_text_non_bytes_payload():
    with pytest.raises(ValueError, match="bytes or text"):
        parse_xbrl_document(123, "https://example.com/x")
