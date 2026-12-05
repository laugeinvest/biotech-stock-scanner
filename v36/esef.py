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

    def __post_init__(self):
        if not isinstance(self.concept, str) or not self.concept.strip():
            raise ValueError("ESEF fact concept is required")
        if not isinstance(self.raw_value, str):
            raise TypeError("ESEF raw value must be a string")
        if self.numeric_value is not None and (
            not isinstance(self.numeric_value, Decimal) or not self.numeric_value.is_finite()
        ):
            raise ValueError("ESEF numeric value must be a finite Decimal or None")
        if self.scale is not None and (not isinstance(self.scale, int) or isinstance(self.scale, bool)):
            raise ValueError("ESEF scale must be an integer or None")
        if not isinstance(self.hidden, bool):
            raise ValueError("ESEF hidden flag must be a boolean")
        if not isinstance(self.source_url, str) or not self.source_url.startswith("https://"):
            raise ValueError("ESEF source URL must be HTTPS")
        if not isinstance(self.retrieved_at, datetime) or self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("ESEF retrieved_at must be timezone-aware")
        for name, value in (("context_ref", self.context_ref), ("unit_ref", self.unit_ref),
                            ("sign", self.sign), ("context_xml", self.context_xml),
                            ("unit_definition", self.unit_definition), ("decimals", self.decimals)):
            if value is not None and not isinstance(value, str):
                raise ValueError(f"ESEF {name} must be a string or None")
        if self.sign is not None and (not isinstance(self.sign, str) or self.sign not in {"+", "-"}):
            raise ValueError("ESEF sign must be +, - or None")


@dataclass(frozen=True)
class EsefDocument:
    source_url: str
    retrieved_at: datetime
    facts: tuple[EsefFact,...]
    contexts: dict[str,str]
    units: dict[str,str]
    warnings: tuple[str,...]

    def __post_init__(self):
        if not isinstance(self.source_url, str) or not self.source_url.startswith("https://"):
            raise ValueError("ESEF document source URL must be HTTPS")
        if not isinstance(self.retrieved_at, datetime) or self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("ESEF document retrieval time must be timezone-aware")
        if not isinstance(self.facts, tuple) or any(not isinstance(item, EsefFact) for item in self.facts):
            raise TypeError("ESEF document facts must be a tuple of EsefFact records")
        for name, mapping in (("contexts", self.contexts), ("units", self.units)):
            if not isinstance(mapping, dict) or any(
                not isinstance(key, str) or not isinstance(value, str)
                for key, value in mapping.items()
            ):
                raise TypeError(f"ESEF {name} must be a string-to-string mapping")
        if not isinstance(self.warnings, tuple) or any(not isinstance(item, str) for item in self.warnings):
            raise TypeError("ESEF warnings must be a tuple of strings")


def normalize_esef_document(parsed: dict, source_url: str, retrieved_at: datetime | None = None) -> EsefDocument:
    if not isinstance(parsed,dict) or parsed.get("document_type")!="ESEF_INLINE_XBRL":
        raise ValueError("Expected parsed ESEF Inline XBRL document")
    if not isinstance(source_url,str) or not source_url.startswith("https://"):
        raise ValueError("ESEF source URL must be HTTPS")
    retrieved_at=retrieved_at or datetime.now(timezone.utc)
    if not isinstance(retrieved_at, datetime) or retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be a timezone-aware datetime")
    contexts=parsed.get("contexts") or {}
    units=parsed.get("units") or {}
    if not isinstance(contexts,dict) or not isinstance(units,dict):
        raise ValueError("ESEF contexts and units must be mappings")
    if any(not isinstance(key,str) or not isinstance(value,str) for key,value in contexts.items()):
        raise ValueError("ESEF contexts must map string references to XML strings")
    if any(not isinstance(key,str) or not isinstance(value,str) for key,value in units.items()):
        raise ValueError("ESEF units must map string references to definitions")
    rows=parsed.get("facts")
    if not isinstance(rows,list):
        raise ValueError("ESEF facts must be a list")
    facts=[]
    warnings=[]
    for row in rows:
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
        if context_ref is not None and not isinstance(context_ref,str):
            warnings.append(f"Invalid ESEF context reference omitted: {row['concept']}")
            context_ref=None
        if unit_ref is not None and not isinstance(unit_ref,str):
            warnings.append(f"Invalid ESEF unit reference omitted: {row['concept']}")
            unit_ref=None
        if context_ref and context_ref not in contexts:
            warnings.append(f"Missing ESEF context reference for {row['concept']}: {context_ref}")
        if unit_ref and unit_ref not in units:
            warnings.append(f"Missing ESEF unit reference for {row['concept']}: {unit_ref}")
        scale=row.get("scale")
        if scale is not None and (not isinstance(scale,int) or isinstance(scale,bool)):
            warnings.append(f"Invalid ESEF scale omitted: {row['concept']}")
            scale=None
        hidden=row.get("hidden",False)
        if not isinstance(hidden,bool):
            warnings.append(f"Invalid ESEF hidden flag omitted: {row['concept']}")
            hidden=False
        sign=row.get("sign")
        if sign is not None and (not isinstance(sign,str) or sign not in {"+","-"}):
            warnings.append(f"Invalid ESEF sign omitted: {row['concept']}")
            sign=None
        decimals=row.get("decimals")
        if decimals is not None and (not isinstance(decimals,(str,int)) or isinstance(decimals,bool)):
            warnings.append(f"Invalid ESEF decimals omitted: {row['concept']}")
            decimals=None
        facts.append(EsefFact(
            concept=row["concept"].strip(),
            context_ref=context_ref,
            unit_ref=unit_ref,
            raw_value=str(row.get("raw_value") or ""),
            numeric_value=numeric,
            decimals=str(decimals) if decimals is not None else None,
            scale=scale,
            sign=row.get("sign"),
            hidden=hidden,
            source_url=source_url,
            retrieved_at=retrieved_at,
            context_xml=contexts.get(context_ref) if context_ref else None,
            unit_definition=units.get(unit_ref) if unit_ref else None,
        ))
    if parsed.get("parser_status")!="PARSED_XML_FACTS_NOT_YET_SEMANTICALLY_MAPPED":
        warnings.append("Unexpected ESEF parser status; review parser compatibility")
    warnings.append("ESEF facts retain issuer-specific taxonomy concepts; no semantic financial mapping is inferred")
    return EsefDocument(source_url,retrieved_at,tuple(facts),dict(contexts),dict(units),tuple(warnings))
