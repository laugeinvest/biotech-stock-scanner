"""Normalize South Korea DART Open API corporation-list records.

This module consumes a parsed DART corpCode/list payload. It does not infer a listing
venue or biotech status from a stock code alone.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from .adapters import AdapterBatch
from .issuers import Issuer

DART_CORPORATION_LIST_URL = "https://opendart.fss.or.kr/api/corpCode.xml"

@dataclass(frozen=True)
class DartCorporationLead:
    corp_code: str
    corp_name: str
    stock_code: str | None
    modify_date: str | None
    source_url: str

def normalize_dart_corporations(payload: dict) -> tuple[DartCorporationLead,...]:
    if not isinstance(payload,dict):
        raise ValueError("DART corporation payload must be an object")
    status=str(payload.get("status","000"))
    if status not in {"000","013"}:
        raise ValueError(f"DART API returned status {status}: {payload.get('message','')}")
    rows=payload.get("list") or payload.get("result") or []
    if not isinstance(rows,list):
        raise ValueError("DART corporation rows must be a list")
    leads=[]
    for row in rows:
        if not isinstance(row,dict):
            continue
        corp_code=str(row.get("corp_code") or "").strip()
        corp_name=str(row.get("corp_name") or "").strip()
        if len(corp_code)!=8 or not corp_code.isdigit() or not corp_name:
            continue
        stock=row.get("stock_code")
        stock_code=str(stock).strip() if stock is not None and str(stock).strip() else None
        if stock_code and (len(stock_code)!=6 or not stock_code.isdigit()):
            stock_code=None
        leads.append(DartCorporationLead(corp_code,corp_name,stock_code,
            str(row.get("modify_date") or "") or None,
            f"https://opendart.fss.or.kr/api/company.json?corp_code={corp_code}"))
    return tuple(leads)

def build_dart_issuer_batch(leads: tuple[DartCorporationLead,...], retrieved_at: datetime | None = None) -> AdapterBatch:
    retrieved_at=retrieved_at or datetime.now(timezone.utc)
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware")
    unique={}
    conflicted=set()
    warnings=[]
    for lead in leads:
        if lead.corp_code in conflicted:
            continue
        previous=unique.get(lead.corp_code)
        if previous and previous.corp_name!=lead.corp_name:
            warnings.append(f"Conflicting DART corporation names for corp_code {lead.corp_code}")
            unique.pop(lead.corp_code,None)
            conflicted.add(lead.corp_code)
            continue
        unique[lead.corp_code]=lead
    issuers=tuple(Issuer(issuer_id=f"dart:{code}",legal_name=lead.corp_name,domicile="KR")
        for code,lead in sorted(unique.items()))
    warnings.extend([
        "DART corporation records include listed and unlisted entities",
        "Six-digit stock codes are retained as discovery metadata; exchange and listing status require verification",
        "Biotech classification requires separate business-description and clinical-evidence review"
    ])
    return AdapterBatch("South Korea DART Open API","KR",retrieved_at,DART_CORPORATION_LIST_URL,issuers,tuple(warnings))



def dart_identifiers(leads: tuple[DartCorporationLead,...]):
    """Return official DART corporation-code identifiers with source provenance."""
    from .issuer_identifiers import IssuerIdentifier
    return tuple(IssuerIdentifier(f"dart:{lead.corp_code}","DART_CORP",lead.corp_code,
        lead.source_url,True) for lead in leads)
