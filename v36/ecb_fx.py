"""Normalize official ECB euro foreign-exchange reference-rate XML.

This is a deterministic parser for downloaded ECB XML, not a network client.
ECB rates are retained as unverified observations until source/data validation
policy explicitly promotes them; no implicit triangulation is performed.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from .fx import FxRate

ECB_DAILY_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.xml"
ECB_SOURCE_NAME = "European Central Bank euro foreign exchange reference rates"
MAX_ECB_XML_BYTES = 20_000_000


def parse_ecb_reference_rates(xml_payload: bytes, retrieved_at: date) -> tuple[FxRate, ...]:
    """Parse dated EUR-to-foreign-currency observations from ECB history XML."""
    if not isinstance(xml_payload, (bytes, bytearray)) or not xml_payload:
        raise ValueError("ECB XML payload is required")
    if not isinstance(retrieved_at, date) or isinstance(retrieved_at, datetime):
        raise ValueError("retrieved_at must be a date, not a datetime")
    if len(xml_payload) > MAX_ECB_XML_BYTES:
        raise ValueError("ECB XML payload exceeds configured size limit")
    upper_payload = bytes(xml_payload).upper()
    if b"<!DOCTYPE" in upper_payload or b"<!ENTITY" in upper_payload:
        raise ValueError("ECB XML declarations and entities are not permitted")
    try:
        root = ElementTree.fromstring(xml_payload)
    except ElementTree.ParseError as exc:
        raise ValueError("ECB response is not valid XML") from exc

    rates = []
    for cube in root.iter():
        if cube.tag.rsplit("}", 1)[-1] != "Cube" or "time" not in cube.attrib:
            continue
        try:
            effective_date = date.fromisoformat(cube.attrib["time"])
        except (TypeError, ValueError):
            continue
        for observation in cube:
            if observation.tag.rsplit("}", 1)[-1] != "Cube":
                continue
            currency = observation.attrib.get("currency")
            raw_rate = observation.attrib.get("rate")
            if not currency or raw_rate is None:
                continue
            try:
                value = Decimal(raw_rate)
                rates.append(FxRate(
                    base_currency="EUR",
                    quote_currency=currency,
                    rate=value,
                    effective_date=effective_date,
                    source_name=ECB_SOURCE_NAME,
                    source_url=ECB_DAILY_URL,
                    retrieved_at=retrieved_at,
                    verified=False,
                ))
            except (InvalidOperation, ValueError):
                # Malformed observations are omitted; callers can detect missing pairs.
                continue
    # Duplicate pair/date observations are intentionally retained. The batch converter
    # quarantines ambiguity rather than selecting one arbitrarily.
    return tuple(sorted(rates, key=lambda item: (item.effective_date, item.quote_currency)))


def fetch_ecb_reference_rates(opener=None, retrieved_at: date | None=None,
                              timeout: int=20) -> tuple[FxRate,...]:
    """Fetch ECB history over fixed HTTPS with a strict response-size ceiling."""
    if not isinstance(timeout,int) or isinstance(timeout,bool) or timeout<=0:
        raise ValueError("timeout must be a positive integer")
    if retrieved_at is None:
        retrieved_at=date.today()
    if not isinstance(retrieved_at,date) or isinstance(retrieved_at,datetime):
        raise ValueError("retrieved_at must be a date, not a datetime")
    request=Request(ECB_DAILY_URL,headers={
        "User-Agent":"V36-Biotech-Scanner/36.0 (public-data research)",
        "Accept":"application/xml,text/xml;q=0.9,*/*;q=0.1",
    })
    open_url=opener or urlopen
    with open_url(request,timeout=timeout) as response:
        payload=response.read(MAX_ECB_XML_BYTES+1)
    if len(payload)>MAX_ECB_XML_BYTES:
        raise ValueError("ECB XML payload exceeds configured size limit")
    return parse_ecb_reference_rates(payload,retrieved_at)
