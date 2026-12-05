from datetime import datetime, timezone
from decimal import Decimal
import pytest
from v36.esef import normalize_esef_document

def parsed():
    return {"document_type":"ESEF_INLINE_XBRL","contexts":{"c1":"<context/>"},"units":{"u1":"EUR"},
        "facts":[{"concept":"ifrs-full:Revenue","context_ref":"c1","unit_ref":"u1","raw_value":"100",
        "numeric_value":"100000","decimals":"-3","scale":3,"sign":None,"hidden":False}],
        "parser_status":"PARSED_XML_FACTS_NOT_YET_SEMANTICALLY_MAPPED"}

def test_preserves_numeric_fact_provenance_and_context():
    result=normalize_esef_document(parsed(),"https://issuer.example/report.xhtml",datetime(2026,12,5,tzinfo=timezone.utc))
    assert result.facts[0].numeric_value==Decimal("100000")
    assert result.facts[0].context_xml=="<context/>"
    assert result.facts[0].unit_definition=="EUR"
    assert result.facts[0].source_url.endswith("report.xhtml")

def test_missing_context_or_unit_is_warned_not_guessed():
    data=parsed()
    data["facts"][0]["context_ref"]="missing"
    data["facts"][0]["unit_ref"]="missing"
    result=normalize_esef_document(data,"https://issuer.example/report.xhtml")
    assert result.facts[0].context_xml is None
    assert any("Missing ESEF context" in warning for warning in result.warnings)
    assert any("Missing ESEF unit" in warning for warning in result.warnings)

def test_rejects_non_https_and_naive_retrieval_time():
    with pytest.raises(ValueError):
        normalize_esef_document(parsed(),"http://issuer.example/report.xhtml")
    with pytest.raises(ValueError):
        normalize_esef_document(parsed(),"https://issuer.example/report.xhtml",datetime(2026,1,1))

def test_nonfinite_numeric_fact_is_not_promoted():
    data=parsed()
    data["facts"][0]["numeric_value"]="NaN"
    result=normalize_esef_document(data,"https://issuer.example/report.xhtml")
    assert result.facts[0].numeric_value is None
    assert any("Non-finite" in warning for warning in result.warnings)

def test_wrong_document_type_is_rejected():
    with pytest.raises(ValueError):
        normalize_esef_document({"document_type":"OTHER"},"https://issuer.example/report.xhtml")
