"""Normalize official EDINET filing-list metadata into issuer discovery leads.

This module consumes an already retrieved EDINET API v2 payload. It does not claim
that every filer is listed or biotech; identity and listed-security matching remain
separate review steps.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from .adapters import AdapterBatch
from .issuers import Issuer

EDINET_DOCUMENTS_URL = "https://api.edinet-fsa.go.jp/api/v2/documents.json"

@dataclass(frozen=True)
class EdinetDocumentLead:
    document_id: str
    edinet_code: str | None
    corporate_number: str | None
    security_code: str | None
    filer_name: str
    document_type_code: str
    document_description: str | None
    period_start: str | None
    period_end: str | None
    xbrl_available: bool
    source_url: str

def _valid_edinet_code(value):
    return isinstance(value,str) and len(value)==6 and value.startswith("E") and value[1:].isdigit()

def _valid_corporate_number(value):
    return isinstance(value,str) and len(value)==13 and value.isdigit()

def normalize_edinet_documents(payload: dict, retrieved_at: datetime | None = None) -> tuple[EdinetDocumentLead,...]:
    if not isinstance(payload,dict):
        raise ValueError("EDINET payload must be an object")
    metadata=payload.get("metadata") or {}
    status=str(metadata.get("status","200"))
    if status!="200":
        raise ValueError(f"EDINET API returned status {status}: {metadata.get('message','')}")
    results=payload.get("results") or []
    if not isinstance(results,list):
        raise ValueError("EDINET results must be a list")
    leads=[]
    for row in results:
        if not isinstance(row,dict):
            continue
        doc_id=row.get("docID")
        filer=row.get("filerName")
        doc_type=str(row.get("docTypeCode") or "")
        if not isinstance(doc_id,str) or not doc_id.strip() or not isinstance(filer,str) or not filer.strip():
            continue
        # Annual securities reports and other relevant issuer disclosure types.
        if doc_type not in {"120","130","140","150"}:
            continue
        edinet=row.get("edinetCode")
        corp=row.get("JCN")
        sec=row.get("secCode")
        leads.append(EdinetDocumentLead(
            document_id=doc_id.strip(),
            edinet_code=edinet if _valid_edinet_code(edinet) else None,
            corporate_number=corp if _valid_corporate_number(corp) else None,
            security_code=str(sec).strip() if sec is not None and str(sec).strip() else None,
            filer_name=filer.strip(),
            document_type_code=doc_type,
            document_description=str(row.get("docDescription") or "") or None,
            period_start=str(row.get("期間（自）") or "") or None,
            period_end=str(row.get("期間（至）") or "") or None,
            xbrl_available=str(row.get("xbrlFlag") or "").upper() in {"1","TRUE","Y"},
            source_url=f"https://api.edinet-fsa.go.jp/api/v2/documents/{doc_id.strip()}",
        ))
    return tuple(leads)

def build_edinet_issuer_batch(leads: tuple[EdinetDocumentLead,...], retrieved_at: datetime | None = None) -> AdapterBatch:
    retrieved_at=retrieved_at or datetime.now(timezone.utc)
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware")
    grouped={}
    conflicted=set()
    warnings=[]
    for lead in leads:
        # Prefer the Japanese corporate number as the legal-entity key; use EDINET
        # code only when no valid corporate number is supplied.
        key=("jcn:"+lead.corporate_number) if lead.corporate_number else (
            "edinet:"+lead.edinet_code if lead.edinet_code else None)
        if key is None:
            warnings.append(f"Unmatched EDINET filer identity: {lead.filer_name}")
            continue
        if key in conflicted:
            continue
        previous=grouped.get(key)
        if previous and previous.filer_name!=lead.filer_name:
            warnings.append(f"Conflicting EDINET filer names for identity {key}")
            grouped.pop(key,None)
            conflicted.add(key)
            continue
        grouped.setdefault(key,lead)
    issuers=tuple(Issuer(issuer_id=key,legal_name=lead.filer_name,domicile="JP")
        for key,lead in sorted(grouped.items()))
    warnings.extend([
        "EDINET filers are not necessarily exchange-listed companies",
        "Security-code mapping and biotech classification require separate verification",
        "Japanese corporate number is the primary legal-entity key when available; EDINET code is retained as a secondary identifier"
    ])
    return AdapterBatch("Japan FSA EDINET API v2","JP",retrieved_at,EDINET_DOCUMENTS_URL,issuers,tuple(warnings))



def edinet_identifiers(leads: tuple[EdinetDocumentLead,...]):
    """Return typed identifiers; the source record is not a biotech/listing assertion."""
    from .issuer_identifiers import IssuerIdentifier
    records=[]
    edinet_owners={}
    for lead in leads:
        if lead.edinet_code:
            issuer_id=("jcn:"+lead.corporate_number) if lead.corporate_number else "edinet:"+lead.edinet_code
            edinet_owners.setdefault(lead.edinet_code,set()).add(issuer_id)
    for lead in leads:
        issuer_id=("jcn:"+lead.corporate_number) if lead.corporate_number else (
            "edinet:"+lead.edinet_code if lead.edinet_code else None)
        if issuer_id is None:
            continue
        if lead.edinet_code and len(edinet_owners.get(lead.edinet_code,set()))==1:
            records.append(IssuerIdentifier(issuer_id,"EDINET",lead.edinet_code,lead.source_url,True))
        if lead.corporate_number:
            records.append(IssuerIdentifier(issuer_id,"JCN",lead.corporate_number,lead.source_url,True))
    # Deduplicate identical identifiers from repeated filings while preserving first source.
    unique={(record.namespace,record.value,record.issuer_id):record for record in records}
    return tuple(unique.values())
