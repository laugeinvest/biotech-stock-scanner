"""Bounded, conservative XML/XBRL extraction for downloaded regulator documents."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation
from xml.etree import ElementTree as ET
from io import BytesIO

@dataclass(frozen=True)
class ParsedXbrlFact:
    concept: str
    context_ref: str | None
    unit_ref: str | None
    raw_value: str
    numeric_value: Decimal | None
    decimals: str | None
    scale: int | None
    sign: str | None
    source_url: str
    retrieved_at: datetime

@dataclass(frozen=True)
class ParsedXbrlDocument:
    facts: tuple[ParsedXbrlFact,...]
    contexts: dict[str,str]
    units: dict[str,str]
    warnings: tuple[str,...]

def _local(tag: str) -> str:
    return tag.rsplit("}",1)[-1]

def _concept(element,namespaces: dict[str,str]) -> str:
    # Inline XBRL concept is carried by the name attribute, not the ix:nonFraction tag.
    qname=element.attrib.get("name") or element.tag
    if qname.startswith("{"):
        namespace,local=qname[1:].split("}",1)
        return namespace+"#"+local
    if ":" in qname:
        prefix,local=qname.split(":",1)
        return namespaces.get(prefix,"UNRESOLVED:"+prefix)+"#"+local
    return qname

def _safe_xml(data: bytes | str, max_bytes: int):
    if not isinstance(max_bytes,int) or isinstance(max_bytes,bool) or max_bytes<=0:
        raise ValueError("max_bytes must be a positive integer")
    if not isinstance(data,(bytes,str)):
        raise ValueError("XBRL document must be bytes or text")
    raw=data.encode("utf-8") if isinstance(data,str) else data
    if not raw or len(raw)>max_bytes:
        raise ValueError("XBRL document is empty or exceeds configured size limit")
    # Removing NUL bytes before scanning also detects DTD declarations in UTF-16 XML.
    upper=raw.replace(bytes((0,)),b"").upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ValueError("XBRL DTD and entity declarations are not accepted")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError("Malformed XBRL XML document") from exc

def parse_xbrl_document(data: bytes | str,source_url: str,
                        retrieved_at: datetime | None=None,
                        max_bytes: int=25_000_000) -> ParsedXbrlDocument:
    if not isinstance(source_url,str) or not source_url.startswith("https://"):
        raise ValueError("XBRL source URL must be HTTPS")
    retrieved_at=retrieved_at or datetime.now(timezone.utc)
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware")
    # Enforce byte limits and reject DTD/entity declarations before namespace
    # iterparse touches the untrusted document.
    root=_safe_xml(data,max_bytes)
    raw=data.encode("utf-8") if isinstance(data,str) else data
    namespaces={}
    try:
        for _,item in ET.iterparse(BytesIO(raw),events=("start-ns",)):
            prefix,uri=item
            namespaces[prefix or ""]=uri
    except ET.ParseError as exc:
        raise ValueError("Malformed XBRL XML namespace declarations") from exc
    contexts={}
    units={}
    facts=[]
    warnings=[]
    for node in root.iter():
        kind=_local(node.tag)
        if kind=="context" and node.attrib.get("id"):
            key=node.attrib["id"]
            contexts[key]=ET.tostring(node,encoding="unicode")
        elif kind=="unit" and node.attrib.get("id"):
            key=node.attrib["id"]
            measures=[(item.text or "").strip() for item in node.iter() if _local(item.tag)=="measure"]
            units[key]="*".join(measures)
    infrastructure={"context","unit","entity","period","identifier","segment","scenario","measure","divide"}
    for node in root.iter():
        kind=_local(node.tag)
        if kind in infrastructure:
            continue
        context_ref=node.attrib.get("contextRef")
        inline_fact=kind in {"nonFraction","nonNumeric"}
        namespace=node.tag[1:].split("}",1)[0] if isinstance(node.tag,str) and node.tag.startswith("{") else ""
        infrastructure_namespace=("xbrl.org/2003/instance","xbrl.org/2003/linkbase","xbrl.org/2013/inlineXBRL")
        traditional_fact=(bool(context_ref) and len(list(node))==0
            and not any(marker in namespace for marker in infrastructure_namespace))
        if not inline_fact and not traditional_fact:
            # Ignore document structure, footnotes and presentation metadata.
            continue
        if not context_ref:
            warnings.append("Skipped XBRL fact without contextRef")
            continue
        if kind=="fraction":
            warnings.append("Inline XBRL fraction requires specialized parsing and was skipped")
            continue
        # ix:exclude content is not part of an Inline XBRL fact's value.
        def visible_text(element):
            parts=[element.text or ""]
            for child in list(element):
                if _local(child.tag)!="exclude":
                    parts.append(visible_text(child))
                parts.append(child.tail or "")
            return "".join(parts)
        raw=visible_text(node).strip()
        numeric=None
        scale=None
        scale_raw=node.attrib.get("scale")
        if scale_raw is not None:
            try: scale=int(scale_raw)
            except ValueError: warnings.append("Invalid inline XBRL scale omitted")
        if kind=="nonFraction" or (not inline_fact and node.attrib.get("unitRef")):
            normalized=raw.replace(",","").replace("−","-").replace(" ","")
            try:
                numeric=Decimal(normalized)
                if not numeric.is_finite(): numeric=None
            except InvalidOperation:
                warnings.append("Unparseable XBRL numeric fact omitted from numeric values")
            # Keep the lexical numeric value unscaled; consumers apply sign and scale once.
        facts.append(ParsedXbrlFact(
            concept=_concept(node,namespaces),context_ref=context_ref,
            unit_ref=node.attrib.get("unitRef"),raw_value=raw,
            numeric_value=numeric,decimals=node.attrib.get("decimals"),
            scale=scale,sign=node.attrib.get("sign"),source_url=source_url,
            retrieved_at=retrieved_at))
    if not facts:
        warnings.append("No inline XBRL nonFraction/nonNumeric facts found; document may be traditional XBRL")
    for fact in facts:
        if fact.context_ref not in contexts:
            warnings.append(f"Fact references missing context: {fact.context_ref}")
        if fact.unit_ref and fact.unit_ref not in units:
            warnings.append(f"Fact references missing unit: {fact.unit_ref}")
    return ParsedXbrlDocument(tuple(facts),contexts,units,tuple(dict.fromkeys(warnings)))


def to_esef_document(parsed: ParsedXbrlDocument,source_url: str):
    """Adapt generic inline-XBRL extraction to the existing ESEF fact model."""
    from .esef import EsefDocument,EsefFact
    if not isinstance(source_url,str) or not source_url.startswith("https://"):
        raise ValueError("ESEF source URL must be HTTPS")
    facts=[]
    for item in parsed.facts:
        facts.append(EsefFact(
            concept=item.concept,
            context_ref=item.context_ref,
            unit_ref=item.unit_ref,
            raw_value=item.raw_value,
            numeric_value=item.numeric_value,
            decimals=item.decimals,
            scale=item.scale,
            sign=item.sign,
            hidden=False,
            source_url=item.source_url,
            retrieved_at=item.retrieved_at,
            context_xml=parsed.contexts.get(item.context_ref) if item.context_ref else None,
            unit_definition=parsed.units.get(item.unit_ref) if item.unit_ref else None,
        ))
    retrieved=max((item.retrieved_at for item in parsed.facts),default=datetime.now(timezone.utc))
    return EsefDocument(source_url,retrieved,tuple(facts),dict(parsed.contexts),
        dict(parsed.units),parsed.warnings)
