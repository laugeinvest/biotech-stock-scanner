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
import threading
import math
import re
from urllib.parse import urlparse

_EDINET_LOCK=threading.Lock()
_EDINET_LAST_REQUEST=0.0

EDINET_DOCUMENTS_URL = "https://api.edinet-fsa.go.jp/api/v2/documents.json"


class _RejectEdinetRedirects(__import__("urllib.request", fromlist=["HTTPRedirectHandler"]).HTTPRedirectHandler):
    """Never forward an EDINET Subscription-Key through an HTTP redirect."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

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
    metadata=payload.get("metadata", {})
    if metadata is None:
        metadata={}
    if not isinstance(metadata, dict):
        raise ValueError("EDINET metadata must be an object")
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
        if (
            not isinstance(doc_id, str)
            or doc_id != doc_id.strip()
            or not re.fullmatch(r"[A-Za-z0-9_-]+", doc_id)
            or not isinstance(filer, str)
            or not filer.strip()
        ):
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
            period_start=str(row.get("periodStart") or row.get("期間（自）") or "") or None,
            period_end=str(row.get("periodEnd") or row.get("期間（至）") or "") or None,
            xbrl_available=str(row.get("xbrlFlag") or "").upper() in {"1","TRUE","Y"},
            source_url=f"https://api.edinet-fsa.go.jp/api/v2/documents/{doc_id.strip()}",
        ))
    return tuple(leads)

def build_edinet_issuer_batch(leads: tuple[EdinetDocumentLead,...], retrieved_at: datetime | None = None) -> AdapterBatch:
    if not isinstance(leads, (tuple, list)) or any(
        not isinstance(lead, EdinetDocumentLead) for lead in leads
    ):
        raise TypeError("EDINET leads must be a tuple or list of EdinetDocumentLead records")
    retrieved_at=retrieved_at or datetime.now(timezone.utc)
    if not isinstance(retrieved_at, datetime) or retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be a timezone-aware datetime")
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
    rejected_records=sum(
        1 for lead in leads
        if not (
            ("jcn:"+lead.corporate_number) if lead.corporate_number
            else ("edinet:"+lead.edinet_code if lead.edinet_code else None)
        ) or (
            (("jcn:"+lead.corporate_number) if lead.corporate_number
             else "edinet:"+lead.edinet_code) in conflicted
        )
    )
    warnings.extend([
        "EDINET filers are not necessarily exchange-listed companies",
        "Security-code mapping and biotech classification require separate verification",
        "Japanese corporate number is the primary legal-entity key when available; EDINET code is retained as a secondary identifier"
    ])
    return AdapterBatch(
        "Japan FSA EDINET API v2","JP",retrieved_at,EDINET_DOCUMENTS_URL,
        issuers,tuple(warnings),discovered_records=len(leads),
        rejected_records=rejected_records,
    )



def edinet_identifiers(leads: tuple[EdinetDocumentLead,...]):
    """Return typed identifiers; the source record is not a biotech/listing assertion."""
    if not isinstance(leads, (tuple, list)) or any(
        not isinstance(lead, EdinetDocumentLead) for lead in leads
    ):
        raise TypeError("EDINET identifiers require typed EdinetDocumentLead records")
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


class EdinetClient:
    """Read-only EDINET API v2 client; API key is supplied at runtime."""
    def __init__(self,api_key: str,timeout: int=45,opener=None,min_interval_seconds: float=3.5,max_response_bytes: int=100_000_000,retry_attempts: int=3,retry_base_seconds: float=1.0,retry_max_seconds: float=8.0):
        if not isinstance(api_key,str) or not api_key.strip():
            raise ValueError("EDINET API key is required; provide it from a runtime secret")
        if not isinstance(timeout,int) or isinstance(timeout,bool) or timeout<=0:
            raise ValueError("timeout must be a positive integer")
        if (not isinstance(min_interval_seconds,(int,float))
                or isinstance(min_interval_seconds,bool)
                or not math.isfinite(min_interval_seconds)
                or min_interval_seconds<3.5):
            raise ValueError("EDINET request interval must be finite and at least 3.5 seconds")
        if not isinstance(max_response_bytes,int) or isinstance(max_response_bytes,bool) or max_response_bytes<=0:
            raise ValueError("max_response_bytes must be a positive integer")
        if opener is not None and not callable(opener):
            raise TypeError("EDINET opener must be callable")
        if any(character in api_key for character in "\r\n"):
            raise ValueError("EDINET API key must not contain line breaks")
        self.api_key=api_key.strip()
        self.timeout=timeout
        if opener is None:
            from urllib.request import build_opener
            self.opener=build_opener(_RejectEdinetRedirects()).open
        else:
            self.opener=opener
        self.min_interval_seconds=min_interval_seconds
        self.max_response_bytes=max_response_bytes
        if not isinstance(retry_attempts,int) or isinstance(retry_attempts,bool) or not 0<=retry_attempts<=5:
            raise ValueError("retry_attempts must be an integer from 0 to 5")
        if not isinstance(retry_base_seconds,(int,float)) or isinstance(retry_base_seconds,bool) or not math.isfinite(retry_base_seconds) or retry_base_seconds<0:
            raise ValueError("retry_base_seconds must be finite and non-negative")
        if not isinstance(retry_max_seconds,(int,float)) or isinstance(retry_max_seconds,bool) or not math.isfinite(retry_max_seconds) or retry_max_seconds<retry_base_seconds or retry_max_seconds>60:
            raise ValueError("retry_max_seconds must be finite, at least the base delay and at most 60")
        self.retry_attempts=retry_attempts
        self.retry_base_seconds=float(retry_base_seconds)
        self.retry_max_seconds=float(retry_max_seconds)

    def _get(self,url: str,params: dict) -> bytes:
        import time
        from urllib.parse import urlencode
        from urllib.request import Request
        parsed=urlparse(url)
        if (parsed.scheme!="https"
                or parsed.hostname!="api.edinet-fsa.go.jp"
                or parsed.port not in (None, 443)
                or parsed.username is not None
                or parsed.password is not None
                or parsed.fragment
                or (parsed.path != "/api/v2/documents.json"
                    and not re.fullmatch(r"/api/v2/documents/[A-Za-z0-9_-]+", parsed.path))):
            raise ValueError("EDINET transport accepts canonical official HTTPS document endpoints only")
        if not isinstance(params,dict):
            raise TypeError("EDINET request parameters must be a dictionary")
        global _EDINET_LAST_REQUEST
        import time
        from datetime import datetime, timezone
        from email.utils import parsedate_to_datetime
        from urllib.error import HTTPError, URLError
        from urllib.parse import urlencode
        from urllib.request import Request,urlopen
        query=urlencode({**params,"Subscription-Key":self.api_key})
        request=Request(f"{url}?{query}",headers={"User-Agent":"V36 biotech scanner"})
        transient_statuses={408,425,429,500,502,503,504}
        for attempt in range(self.retry_attempts+1):
            try:
                with _EDINET_LOCK:
                    interval=max(3.5,self.min_interval_seconds)
                    request_started=time.monotonic()
                    wait=interval-(request_started-_EDINET_LAST_REQUEST)
                    if wait>0:
                        time.sleep(wait)
                    _EDINET_LAST_REQUEST=request_started+max(0.0,wait)
                    response=self.opener(request,timeout=self.timeout)
                    try:
                        payload=response.read(self.max_response_bytes+1)
                        if len(payload)>self.max_response_bytes:
                            raise ValueError("EDINET response exceeds configured size limit")
                    finally:
                        close=getattr(response,"close",None)
                        if callable(close):
                            close()
                return payload
            except HTTPError as exc:
                if exc.code not in transient_statuses or attempt>=self.retry_attempts:
                    raise
                retry_after=exc.headers.get("Retry-After") if exc.headers else None
                delay=None
                if retry_after:
                    try:
                        delay=max(0.0,float(retry_after))
                    except (TypeError,ValueError):
                        try:
                            retry_date=parsedate_to_datetime(retry_after)
                            if retry_date.tzinfo is None:
                                retry_date=retry_date.replace(tzinfo=timezone.utc)
                            delay=max(0.0,(retry_date-datetime.now(timezone.utc)).total_seconds())
                        except (TypeError,ValueError,OverflowError):
                            delay=None
                if delay is None:
                    delay=self.retry_base_seconds*(2**attempt)
                time.sleep(min(self.retry_max_seconds,delay))
            except (URLError,TimeoutError,ConnectionError):
                if attempt>=self.retry_attempts:
                    raise
                time.sleep(min(self.retry_max_seconds,self.retry_base_seconds*(2**attempt)))
        raise RuntimeError("EDINET retry loop exited unexpectedly")

    def list_documents(self,filing_date):
        import json
        from datetime import date
        if isinstance(filing_date,str):
            raw_filing_date=filing_date
            try: filing_date=date.fromisoformat(raw_filing_date)
            except ValueError as exc: raise ValueError("filing_date must be YYYY-MM-DD") from exc
            if filing_date.isoformat() != raw_filing_date:
                raise ValueError("filing_date must be canonical YYYY-MM-DD")
        if not isinstance(filing_date,date) or isinstance(filing_date,datetime):
            raise ValueError("filing_date must be a calendar date or ISO date string")
        payload=json.loads(self._get(EDINET_DOCUMENTS_URL,{"date":filing_date.isoformat(),"type":2}))
        if not isinstance(payload,dict):
            raise ValueError("EDINET response must be a JSON object")
        metadata=payload.get("metadata", {})
        if metadata is None:
            metadata={}
        if not isinstance(metadata,dict):
            raise ValueError("EDINET response metadata must be an object")
        if str(metadata.get("status","200"))!="200":
            raise ValueError(f"EDINET API error: {metadata.get('message','')}")
        return payload

    def download_document(self,document_id: str,document_type: int=1) -> bytes:
        from io import BytesIO
        from zipfile import ZipFile,BadZipFile
        import re
        if not isinstance(document_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]+",document_id):
            raise ValueError("invalid EDINET document ID")
        if not isinstance(document_type,int) or isinstance(document_type,bool) or document_type not in {1,2,3,4,5}:
            raise ValueError("EDINET document type must be 1, 2, 3, 4 or 5")
        payload=self._get(f"https://api.edinet-fsa.go.jp/api/v2/documents/{document_id}",{"type":document_type})
        try:
            with ZipFile(BytesIO(payload)) as archive:
                if sum(info.file_size for info in archive.infolist())>self.max_response_bytes:
                    raise ValueError("EDINET expanded archive exceeds configured size limit")
                if archive.testzip() is not None:
                    raise ValueError("EDINET ZIP archive failed CRC validation")
        except BadZipFile as exc:
            raise ValueError("EDINET document response was not a valid ZIP archive") from exc
        return payload


    def download_xbrl_members(self,document_id: str) -> dict[str,bytes]:
        """Download and safely extract XBRL/XML members from one EDINET filing."""
        from .edinet_documents import extract_edinet_xbrl_members
        payload=self.download_document(document_id,document_type=1)
        return extract_edinet_xbrl_members(payload,
            max_expanded_bytes=self.max_response_bytes,
            max_member_bytes=min(self.max_response_bytes,25_000_000))


    def parse_xbrl_documents(self,document_id: str):
        """Download and parse all XBRL/XML members from one EDINET filing."""
        from .edinet_xbrl import parse_edinet_xbrl_members
        members=self.download_xbrl_members(document_id)
        return parse_edinet_xbrl_members(members,document_id)

    def fetch_batch(self,filing_date) -> AdapterBatch:
        payload=self.list_documents(filing_date)
        leads=normalize_edinet_documents(payload)
        return build_edinet_issuer_batch(leads)
