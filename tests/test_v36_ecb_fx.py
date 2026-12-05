from datetime import date
from decimal import Decimal
import pytest

from v36.ecb_fx import parse_ecb_reference_rates


XML = b"""<?xml version="1.0"?>
<gesmes:Envelope xmlns:gesmes="http://www.gesmes.org/xml/2002-08-01"
 xmlns="http://www.ecb.int/vocabulary/2002-08-01/eurofxref">
 <Cube><Cube time="2025-12-31">
  <Cube currency="USD" rate="1.1750"/>
  <Cube currency="JPY" rate="183.25"/>
  <Cube currency="KRW" rate="1710.50"/>
 </Cube></Cube>
</gesmes:Envelope>"""


def test_parses_eur_base_rates_with_exact_date_and_provenance():
    rates = parse_ecb_reference_rates(XML, date(2026, 1, 2))
    assert [rate.quote_currency for rate in rates] == ["JPY", "KRW", "USD"]
    usd = next(rate for rate in rates if rate.quote_currency == "USD")
    assert usd.base_currency == "EUR"
    assert usd.rate == Decimal("1.1750")
    assert usd.effective_date == date(2025, 12, 31)
    assert usd.retrieved_at == date(2026, 1, 2)
    assert usd.verified is False
    assert usd.source_url.startswith("https://www.ecb.europa.eu/")


def test_invalid_xml_is_rejected():
    with pytest.raises(ValueError, match="valid XML"):
        parse_ecb_reference_rates(b"<broken", date(2026, 1, 2))


def test_empty_payload_is_rejected():
    with pytest.raises(ValueError, match="required"):
        parse_ecb_reference_rates(b"", date(2026, 1, 2))


def test_rejects_doctype_and_entity_declarations():
    unsafe = b'<!DOCTYPE x [<!ENTITY e "expanded">]><x>&e;</x>'
    with pytest.raises(ValueError, match="entities"):
        parse_ecb_reference_rates(unsafe, date(2026, 1, 2))


def test_rejects_oversized_xml_payload(monkeypatch):
    import v36.ecb_fx as module
    monkeypatch.setattr(module, "MAX_ECB_XML_BYTES", 8)
    with pytest.raises(ValueError, match="size limit"):
        parse_ecb_reference_rates(XML, date(2026, 1, 2))
