"""SEC companyfacts reader; returns raw, period-specific facts with provenance."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from .sec_http import sec_get_json, sec_user_agent

@dataclass(frozen=True)
class SecXbrlFact:
    cik: str
    taxonomy: str
    concept: str
    label: str
    value: Decimal
    unit: str
    start: str | None
    end: str
    form: str | None
    filed: str | None
    accession_number: str | None
    frame: str | None
    source_url: str
    retrieved_at: datetime

    def __post_init__(self):
        if not isinstance(self.cik, str) or not self.cik.isdigit() or not 1 <= len(self.cik) <= 10:
            raise ValueError("SEC XBRL CIK must contain one to ten digits")
        for name, value in (("taxonomy", self.taxonomy), ("concept", self.concept),
                            ("label", self.label), ("unit", self.unit)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"SEC XBRL {name} is required")
        if not isinstance(self.value, Decimal) or not self.value.is_finite():
            raise ValueError("SEC XBRL value must be a finite Decimal")
        try:
            date.fromisoformat(self.end)
            if self.start is not None:
                date.fromisoformat(self.start)
            if self.filed is not None:
                date.fromisoformat(self.filed)
        except (TypeError, ValueError) as exc:
            raise ValueError("SEC XBRL fact dates must be ISO calendar dates") from exc
        for name, value in (("form", self.form), ("filed", self.filed),
                            ("accession_number", self.accession_number), ("frame", self.frame),
                            ("start", self.start)):
            if value is not None and not isinstance(value, str):
                raise ValueError(f"SEC XBRL {name} must be a string or None")
        if not isinstance(self.source_url, str) or not self.source_url.startswith("https://"):
            raise ValueError("SEC XBRL source URL must be HTTPS")
        if not isinstance(self.retrieved_at, datetime) or self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("SEC XBRL retrieved_at must be timezone-aware")


class SecCompanyFactsClient:
    def __init__(self,user_agent=None,opener=None,min_interval=0.125):
        self.user_agent=sec_user_agent(user_agent)
        if min_interval < 0.1: raise ValueError("SEC request interval must be at least 0.1 seconds")
        self.opener=opener
        self.min_interval=min_interval
    def fetch(self,cik: str | int) -> tuple[SecXbrlFact,...]:
        digits=str(cik).strip()
        if not digits.isdigit() or not 1<=int(digits)<=9999999999:
            raise ValueError("CIK must be a positive integer with at most 10 digits")
        normalized=f"{int(digits):010d}"
        url=f"https://data.sec.gov/api/xbrl/companyfacts/CIK{normalized}.json"
        payload=sec_get_json(url,self.user_agent,self.opener,self.min_interval)
        if not isinstance(payload, dict) or not isinstance(payload.get("facts"), dict):
            raise ValueError("SEC companyfacts response must contain a facts object")
        retrieved=datetime.now(timezone.utc); facts=[]
        for taxonomy,concepts in payload["facts"].items():
            if not isinstance(taxonomy,str) or not taxonomy.strip() or not isinstance(concepts,dict):
                raise ValueError("SEC companyfacts taxonomy entries must be named objects")
            for concept,details in concepts.items():
                if not isinstance(concept,str) or not concept.strip() or not isinstance(details,dict):
                    raise ValueError("SEC companyfacts concepts must be named objects")
                label=details.get("label") or concept
                if not isinstance(label,str) or not label.strip():
                    raise ValueError("SEC companyfacts concept label must be a non-empty string")
                units=details.get("units")
                if units is None:
                    units={}
                if not isinstance(units,dict):
                    raise ValueError(f"SEC companyfacts units for {concept} must be an object")
                for unit,entries in units.items():
                    if not isinstance(unit,str) or not unit.strip() or not isinstance(entries,list):
                        raise ValueError(f"SEC companyfacts observations for {concept} must be lists")
                    for entry in entries:
                        if not isinstance(entry,dict):
                            raise ValueError(f"SEC companyfacts observation for {concept} must be an object")
                        try:
                            value=Decimal(str(entry["val"]))
                            end=str(entry["end"]); start=entry.get("start")
                            if not value.is_finite() or len(end)!=10: continue
                            facts.append(SecXbrlFact(normalized,taxonomy,concept,label,value,unit,
                                str(start) if start else None,end,entry.get("form"),entry.get("filed"),
                                entry.get("accn"),entry.get("frame"),url,retrieved))
                        except (KeyError,InvalidOperation,TypeError,ValueError):
                            continue
        return tuple(facts)
