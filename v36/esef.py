"""Provenance-preserving normalization of parsed ESEF Inline XBRL facts.

Consumes the parsed dictionary produced by the V35 ESEF XHTML parser. It deliberately
does not map arbitrary extension concepts to financial metrics or infer issuer identity.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

@dataclass(frozen=True)
class EsefFact:
    concept: str
    context_ref: str | None
    unit_ref: str | None
    raw_value: str
    numeric_value: Decimal | None
    decimals: str | None
    scale: int | None
    sign: str | None
    hidden: bool
    source_url: str
    retrieved_at: datetime
    context_xml: str | None
    unit_definition: str | None

@dataclass(frozen=True)
class EsefDocument:
    source_url: str
    retrieved_at: datetime
    facts: tuple[EsefFact,...]
    contexts: dict[str,str]
    units: dict[str,str]
    warnings: tuple[str,...]

def normalize_esef_document(parsed: dict, source_url: str, retrieved_at: datetime | None = None) -> EsefDocument:
    if not isinstance(parsed,dict) or parsed.get("document_type")!="ESEF_INLINE_XBRL":
        raise ValueError("Expected parsed ESEF Inline XBRL document")
    if not isinstance(source_url,str) or not source_url.startswith("https://"):
        raise ValueError("ESEF source URL must be HTTPS")
    retrieved_at=retrieved_at or datetime.now(timezone.utc)
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware")
    contexts=parsed.get("contexts") or {}
    units=parsed.get("units") or {}
    if not isinstance(contexts,dict) or not isinstance(units,dict):
        raise ValueError("ESEF contexts and units must be mappings")
    facts=[]
    warnings=[]
    for row in parsed.get("facts") or []:
        if not isinstance(row,dict) or not isinstance(row.get("concept"),str) or not row["concept"].strip():
            warnings.append("Skipped malformed ESEF fact without concept")
            continue
        numeric=None
        raw_numeric=row.get("numeric_value")
        if raw_numeric is not None:
            try:
                candidate=Decimal(str(raw_numeric))
                if candidate.is_finite():
                    numeric=candidate
                else:
                    warnings.append(f"Non-finite ESEF numeric fact omitted: {row['concept']}")
            except (InvalidOperation,ValueError):
                warnings.append(f"Unparseable ESEF numeric fact omitted: {row['concept']}")
        context_ref=row.get("context_ref")
        unit_ref=row.get("unit_ref")
        if context_ref and context_ref not in contexts:
            warnings.append(f"Missing ESEF context reference for {row['concept']}: {context_ref}")
        if unit_ref and unit_ref not in units:
            warnings.append(f"Missing ESEF unit reference for {row['concept']}: {unit_ref}")
        scale=row.get("scale")
        if scale is not None and (not isinstance(scale,int) or isinstance(scale,bool)):
            warnings.append(f"Invalid ESEF scale omitted: {row['concept']}")
            scale=None
        facts.append(EsefFact(
            concept=row["concept"].strip(),
            context_ref=context_ref,
            unit_ref=unit_ref,
            raw_value=str(row.get("raw_value") or ""),
            numeric_value=numeric,
            decimals=str(row["decimals"]) if row.get("decimals") is not None else None,
            scale=scale,
            sign=row.get("sign"),
            hidden=bool(row.get("hidden",False)),
            source_url=source_url,
            retrieved_at=retrieved_at,
            context_xml=contexts.get(context_ref) if context_ref else None,
            unit_definition=units.get(unit_ref) if unit_ref else None,
        ))
    if parsed.get("parser_status")!="PARSED_XML_FACTS_NOT_YET_SEMANTICALLY_MAPPED":
        warnings.append("Unexpected ESEF parser status; review parser compatibility")
    warnings.append("ESEF facts retain issuer-specific taxonomy concepts; no semantic financial mapping is inferred")
    return EsefDocument(source_url,retrieved_at,tuple(facts),dict(contexts),dict(units),tuple(warnings))
