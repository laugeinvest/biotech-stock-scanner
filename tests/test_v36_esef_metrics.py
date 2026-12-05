from datetime import datetime,timezone
from decimal import Decimal
import pytest
from v36.esef import EsefDocument,EsefFact
from v36.esef_metrics import parse_esef_context_period,select_esef_metric_candidates

INSTANT='<xbrli:context xmlns:xbrli="http://www.xbrl.org/2003/instance" id="c1"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context>'
DURATION='<xbrli:context xmlns:xbrli="http://www.xbrl.org/2003/instance" id="c2"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>'

def test_parse_instant_and_duration_context_periods():
    instant=parse_esef_context_period("c1",INSTANT)
    duration=parse_esef_context_period("c2",DURATION)
    assert instant.instant and instant.end.isoformat()=="2025-12-31"
    assert duration.start.isoformat()=="2025-01-01" and not duration.instant

def test_context_parser_rejects_doctype_and_invalid_dates():
    with pytest.raises(ValueError):
        parse_esef_context_period("c","<!DOCTYPE x [<!ENTITY a 'x'>]><context/>")
    with pytest.raises(ValueError):
        parse_esef_context_period("c","<context><period><instant>not-a-date</instant></period></context>")

def test_cash_metric_requires_instant_and_applies_scale_and_sign():
    fact=EsefFact("ifrs-full:CashAndCashEquivalents","c1","u1","5",Decimal("5"),"-3",-3,"-",False,
        "https://example.com/report",datetime(2026,1,1,tzinfo=timezone.utc),INSTANT,"EUR")
    doc=EsefDocument(fact.source_url,fact.retrieved_at,(fact,),{"c1":INSTANT},{"u1":"EUR"},())
    result=select_esef_metric_candidates(doc,"cash")
    assert result[0].value==Decimal("-0.005")
    assert result[0].period.instant

def test_cash_metric_does_not_accept_duration_context():
    fact=EsefFact("ifrs-full:CashAndCashEquivalents","c2","u1","5",Decimal("5"),None,0,None,False,
        "https://example.com/report",datetime(2026,1,1,tzinfo=timezone.utc),DURATION,"EUR")
    doc=EsefDocument(fact.source_url,fact.retrieved_at,(fact,),{"c2":DURATION},{"u1":"EUR"},())
    assert select_esef_metric_candidates(doc,"cash")==()

def test_unknown_extension_concepts_are_not_guessed():
    fact=EsefFact("custom:CashBalance","c1","u1","5",Decimal("5"),None,0,None,False,
        "https://example.com/report",datetime(2026,1,1,tzinfo=timezone.utc),INSTANT,"EUR")
    doc=EsefDocument(fact.source_url,fact.retrieved_at,(fact,),{"c1":INSTANT},{"u1":"EUR"},())
    assert select_esef_metric_candidates(doc,"cash")==()


def test_dimensioned_context_is_not_promoted_to_unqualified_metric():
    dimensional=INSTANT.replace("</xbrli:entity>",
        '<xbrli:segment><xbrldi:explicitMember dimension="ex:Region">ex:Europe</xbrldi:explicitMember></xbrli:segment></xbrli:entity>')
    fact=EsefFact("ifrs-full:CashAndCashEquivalents","c1","u1","5",Decimal("5"),None,0,None,False,
        "https://example.com/report",datetime(2026,1,1,tzinfo=timezone.utc),dimensional,"EUR")
    doc=EsefDocument(fact.source_url,fact.retrieved_at,(fact,),{"c1":dimensional},{"u1":"EUR"},())
    assert select_esef_metric_candidates(doc,"cash")==()
