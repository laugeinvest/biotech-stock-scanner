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
        if not isinstance(self.cik, str) or not re.fullmatch(r"\\d{10}", self.cik):
            raise ValueError("SEC XBRL CIK must be a ten-digit string")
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
        if not isinstance(self.source_url, str) or not self.source_url.startswith("https://data.sec.gov/"):
            raise ValueError("SEC XBRL source URL must be an official data.sec.gov URL")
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
        for taxonomy,concepts in (payload.get("facts") or {}).items():
            if not isinstance(concepts,dict): continue
            for concept,details in concepts.items():
                if not isinstance(details,dict): continue
                label=str(details.get("label") or concept)
                for unit,entries in (details.get("units") or {}).items():
                    for entry in entries or []:
                        try:
                            value=Decimal(str(entry["val"]))
                            end=str(entry["end"]); start=entry.get("start")
                            if not value.is_finite() or len(end)!=10: continue
                            facts.append(SecXbrlFact(normalized,str(taxonomy),str(concept),label,value,str(unit),
                                str(start) if start else None,end,entry.get("form"),entry.get("filed"),
                                entry.get("accn"),entry.get("frame"),url,retrieved))
                        except (KeyError,InvalidOperation,TypeError,ValueError):
                            continue
        return tuple(facts)
