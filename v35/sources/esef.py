"""ESEF Inline XBRL XHTML fact extractor.

This parses a supplied official ESEF XHTML document. It does not crawl national
Officially Appointed Mechanisms (OAMs); each OAM connector must be separately
configured and tested for its jurisdiction.
"""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from io import BytesIO
from lxml import etree

IX_NS = "http://www.xbrl.org/2013/inlineXBRL"
XBRLI_NS = "http://www.xbrl.org/2003/instance"
NS = {"ix": IX_NS, "xbrli": XBRLI_NS}

@dataclass(frozen=True)
class InlineFact:
    concept: str
    context_ref: str | None
    unit_ref: str | None
    raw_value: str
    numeric_value: str | None
    decimals: str | None
    scale: int | None
    sign: str | None
    continued_at: str | None
    hidden: bool

class ESEFParseError(ValueError):
    pass

def _text(element) -> str:
    return "".join(element.itertext()).strip()

def _scaled_number(raw: str, scale: int | None, sign: str | None) -> str | None:
    compact = raw.replace(",", "").replace("\u00a0", "").strip()
    if not compact or compact in {"-", "—", "–"}:
        return None
    # XBRL numeric facts can use parentheses to indicate negative values.
    negative = compact.startswith("(") and compact.endswith(")")
    compact = compact.strip("()")
    try:
        value = Decimal(compact)
        if scale is not None:
            value *= Decimal(10) ** scale
        if negative or sign == "-":
            value = -abs(value)
        return str(value)
    except InvalidOperation:
        return None

def parse_esef_xhtml(document: bytes) -> dict:
    try:
        parser = etree.XMLParser(recover=False, resolve_entities=False, no_network=True, huge_tree=False)
        root = etree.parse(BytesIO(document), parser).getroot()
    except Exception as exc:
        raise ESEFParseError(f"Document is not well-formed XHTML/XML: {exc}") from exc

    contexts = {}
    for node in root.xpath(".//xbrli:context", namespaces=NS):
        context_id = node.get("id")
        if context_id:
            contexts[context_id] = etree.tostring(node, encoding="unicode")

    units = {}
    for node in root.xpath(".//xbrli:unit", namespaces=NS):
        unit_id = node.get("id")
        if unit_id:
            units[unit_id] = _text(node)

    facts = []
    hidden_ids = {id(node) for node in root.xpath(".//ix:hidden", namespaces=NS)}
    for node in root.xpath(".//ix:nonFraction | .//ix:nonNumeric", namespaces=NS):
        name = node.get("name")
        if not name:
            continue
        raw = _text(node)
        is_numeric = etree.QName(node).localname == "nonFraction"
        try:
            scale = int(node.get("scale")) if node.get("scale") is not None else None
        except ValueError:
            scale = None
        facts.append(InlineFact(
            concept=name,
            context_ref=node.get("contextRef"),
            unit_ref=node.get("unitRef"),
            raw_value=raw,
            numeric_value=_scaled_number(raw, scale, node.get("sign")) if is_numeric else None,
            decimals=node.get("decimals"),
            scale=scale,
            sign=node.get("sign"),
            continued_at=node.get("continuedAt"),
            hidden=any(parent.tag == f"{{{IX_NS}}}hidden" for parent in node.iterancestors())
        ))

    return {
        "document_type": "ESEF_INLINE_XBRL",
        "contexts": contexts,
        "units": units,
        "facts": [fact.__dict__ for fact in facts],
        "fact_count": len(facts),
        "numeric_fact_count": sum(1 for fact in facts if fact["numeric_value"] is not None),
        "parser_status": "PARSED_XML_FACTS_NOT_YET_SEMANTICALLY_MAPPED"
    }
