"""SEC companyfacts reader; returns raw, period-specific facts with provenance."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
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
