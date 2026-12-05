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


class DartClient:
    """Read-only DART corpCode.xml client; API key is supplied at runtime, never stored."""
    def __init__(self,api_key: str,timeout: int=30,opener=None,max_archive_bytes: int=25_000_000):
        if not isinstance(api_key,str) or not api_key.strip():
            raise ValueError("DART API key is required; provide it from a runtime secret")
        if not isinstance(timeout,int) or timeout<=0:
            raise ValueError("timeout must be a positive integer")
        if not isinstance(max_archive_bytes,int) or max_archive_bytes<=0:
            raise ValueError("max_archive_bytes must be positive")
        self.api_key=api_key.strip()
        self.timeout=timeout
        self.opener=opener
        self.max_archive_bytes=max_archive_bytes

    def fetch_corporations(self) -> tuple[DartCorporationLead,...]:
        from urllib.parse import urlencode
        from urllib.request import Request,urlopen
        from io import BytesIO
        from zipfile import ZipFile,BadZipFile
        from xml.etree import ElementTree as ET
        opener=self.opener or urlopen
        query=urlencode({"crtfc_key":self.api_key})
        request=Request(f"{DART_CORPORATION_LIST_URL}?{query}",
            headers={"User-Agent":"V36 biotech scanner contact: configured-at-runtime"})
        response=opener(request,timeout=self.timeout)
        try:
            payload=response.read(self.max_archive_bytes+1)
        finally:
            close=getattr(response,"close",None)
            if callable(close):
                close()
        if len(payload)>self.max_archive_bytes:
            raise ValueError("DART corporation archive exceeds configured size limit")
        try:
            with ZipFile(BytesIO(payload)) as archive:
                if sum(info.file_size for info in archive.infolist())>self.max_archive_bytes:
                    raise ValueError("DART expanded archive exceeds configured size limit")
                names=[name for name in archive.namelist() if name.upper().endswith("CORPCODE.XML")]
                if len(names)!=1:
                    raise ValueError("DART archive must contain exactly one CORPCODE.xml file")
                info=archive.getinfo(names[0])
                if info.file_size>self.max_archive_bytes:
                    raise ValueError("DART XML member exceeds configured size limit")
                if archive.testzip() is not None:
                    raise ValueError("DART corporation archive failed CRC validation")
                xml_bytes=archive.read(names[0])
        except BadZipFile as exc:
            raise ValueError("DART corporation response is not a valid ZIP archive") from exc
        try:
            root=ET.fromstring(xml_bytes)
        except ET.ParseError as exc:
            raise ValueError("DART corporation XML is malformed") from exc
        rows=[]
        for node in root.findall(".//list"):
            rows.append({
                "corp_code":(node.findtext("corp_code") or "").strip(),
                "corp_name":(node.findtext("corp_name") or "").strip(),
                "stock_code":(node.findtext("stock_code") or "").strip(),
                "modify_date":(node.findtext("modify_date") or "").strip(),
            })
        return normalize_dart_corporations({"status":"000","list":rows})


    def fetch_batch(self) -> AdapterBatch:
        """Fetch the current official DART corporation directory as one issuer batch."""
        leads=self.fetch_corporations()
        return build_dart_issuer_batch(leads)
