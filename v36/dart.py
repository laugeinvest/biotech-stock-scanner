"""Normalize South Korea DART Open API corporation-list records.

This module consumes a parsed DART corpCode/list payload. It does not infer a listing
venue or biotech status from a stock code alone.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
import re
from urllib.parse import urlparse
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

    def __post_init__(self):
        if not isinstance(self.corp_code, str) or len(self.corp_code) != 8 or not self.corp_code.isdigit():
            raise ValueError("DART corporation code must contain eight digits")
        if not isinstance(self.corp_name, str) or not self.corp_name.strip():
            raise ValueError("DART corporation name is required")
        if self.stock_code is not None and (
            not isinstance(self.stock_code, str) or len(self.stock_code) != 6
            or not self.stock_code.isdigit()
        ):
            raise ValueError("DART stock code must contain six digits or None")
        if self.modify_date is not None:
            if not isinstance(self.modify_date, str) or not re.fullmatch(r"\d{8}", self.modify_date):
                raise ValueError("DART modify date must use YYYYMMDD or None")
            try:
                datetime.strptime(self.modify_date, "%Y%m%d")
            except ValueError as exc:
                raise ValueError("DART modify date must be a real calendar date") from exc
        if not isinstance(self.source_url, str):
            raise ValueError("DART source URL must be an official HTTPS OpenDART URL")
        if any(ord(character) < 0x20 or ord(character) == 0x7f for character in self.source_url):
            raise ValueError("DART source URL must use the official OpenDART HTTPS host and match its corp_code")
        parsed_url = urlparse(self.source_url)
        if (parsed_url.scheme.casefold() != "https"
                or parsed_url.netloc != "opendart.fss.or.kr"
                or parsed_url.port not in (None, 443)
                or parsed_url.username is not None
                or parsed_url.password is not None
                or parsed_url.path != "/api/company.json"
                or parsed_url.query != f"corp_code={self.corp_code}"
                or parsed_url.fragment):
            raise ValueError("DART source URL must use the official OpenDART HTTPS host and match its corp_code")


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
        modify_date=str(row.get("modify_date") or "").strip() or None
        if modify_date:
            try:
                datetime.strptime(modify_date, "%Y%m%d")
            except ValueError:
                modify_date=None
        leads.append(DartCorporationLead(corp_code,corp_name,stock_code,
            modify_date,
            f"https://opendart.fss.or.kr/api/company.json?corp_code={corp_code}"))
    return tuple(leads)

def build_dart_issuer_batch(leads: tuple[DartCorporationLead,...], retrieved_at: datetime | None = None) -> AdapterBatch:
    if not isinstance(leads, (tuple, list)) or any(
        not isinstance(lead, DartCorporationLead) for lead in leads
    ):
        raise TypeError("DART leads must be a tuple or list of DartCorporationLead records")
    retrieved_at=retrieved_at or datetime.now(timezone.utc)
    if not isinstance(retrieved_at, datetime) or retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be a timezone-aware datetime")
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
    rejected_records=sum(1 for lead in leads if lead.corp_code in conflicted)
    warnings.extend([
        "DART corporation records include listed and unlisted entities",
        "Six-digit stock codes are retained as discovery metadata; exchange and listing status require verification",
        "Biotech classification requires separate business-description and clinical-evidence review"
    ])
    return AdapterBatch(
        "South Korea DART Open API","KR",retrieved_at,DART_CORPORATION_LIST_URL,
        issuers,tuple(warnings),discovered_records=len(leads),
        rejected_records=rejected_records,
    )



def dart_identifiers(leads: tuple[DartCorporationLead,...]):
    """Return official DART corporation-code identifiers with source provenance."""
    if not isinstance(leads, (tuple, list)) or any(
        not isinstance(lead, DartCorporationLead) for lead in leads
    ):
        raise TypeError("DART identifiers require typed DartCorporationLead records")
    from .issuer_identifiers import IssuerIdentifier
    return tuple(IssuerIdentifier(f"dart:{lead.corp_code}","DART_CORP",lead.corp_code,
        lead.source_url,True) for lead in leads)


class DartClient:
    """Read-only DART corpCode.xml client; API key is supplied at runtime, never stored."""
    def __init__(self,api_key: str,timeout: int=30,opener=None,max_archive_bytes: int=25_000_000):
        if not isinstance(api_key,str) or not api_key.strip():
            raise ValueError("DART API key is required; provide it from a runtime secret")
        if not isinstance(timeout,int) or isinstance(timeout,bool) or timeout<=0:
            raise ValueError("timeout must be a positive integer")
        if not isinstance(max_archive_bytes,int) or isinstance(max_archive_bytes,bool) or max_archive_bytes<=0:
            raise ValueError("max_archive_bytes must be a positive integer")
        if opener is not None and not callable(opener):
            raise TypeError("DART opener must be callable")
        if any(character in api_key for character in "\r\n"):
            raise ValueError("DART API key must not contain line breaks")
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
        xml_markup = xml_bytes.replace(b"\x00", b"").upper()
        if b"<!DOCTYPE" in xml_markup or b"<!ENTITY" in xml_markup:
            raise ValueError("DART corporation XML must not contain DTD or entity declarations")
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


    def list_filings(self,corp_code: str,start_date: str,end_date: str,
                     page_size: int=100,max_pages: int=20) -> tuple[dict,...]:
        """Fetch a bounded DART filing list for one verified corporation code."""
        import json
        import re
        from datetime import date
        from urllib.parse import urlencode
        from urllib.request import Request,urlopen
        if not re.fullmatch(r"\d{8}",str(corp_code)):
            raise ValueError("DART corp_code must contain eight digits")
        try:
            start=date.fromisoformat(start_date); end=date.fromisoformat(end_date)
        except (TypeError,ValueError) as exc:
            raise ValueError("DART filing dates must be ISO YYYY-MM-DD") from exc
        if start.isoformat()!=start_date or end.isoformat()!=end_date:
            raise ValueError("DART filing dates must be canonical YYYY-MM-DD")
        if end<start:
            raise ValueError("DART end date precedes start date")
        if (end-start).days>366:
            raise ValueError("DART filing date range cannot exceed 366 days")
        if not isinstance(page_size,int) or isinstance(page_size,bool) or not 1<=page_size<=100:
            raise ValueError("DART page_size must be between 1 and 100")
        if not isinstance(max_pages,int) or isinstance(max_pages,bool) or not 1<=max_pages<=100:
            raise ValueError("DART max_pages must be between 1 and 100")
        results=[]
        seen=set()
        total_pages=None
        completed=False
        opener=self.opener or urlopen
        for page in range(1,max_pages+1):
            params={"crtfc_key":self.api_key,"corp_code":corp_code,
                "bgn_de":start.strftime("%Y%m%d"),"end_de":end.strftime("%Y%m%d"),
                "page_no":page,"page_count":page_size}
            request=Request("https://opendart.fss.or.kr/api/list.json?"+urlencode(params),
                headers={"User-Agent":"V36 biotech scanner"})
            response=opener(request,timeout=self.timeout)
            try:
                payload=response.read(self.max_archive_bytes+1)
            finally:
                close=getattr(response,"close",None)
                if callable(close): close()
            if len(payload)>self.max_archive_bytes:
                raise ValueError("DART filing-list response exceeds configured size limit")
            try:
                data=json.loads(payload)
            except (UnicodeDecodeError,json.JSONDecodeError) as exc:
                raise ValueError("DART filing-list response is not valid JSON") from exc
            if not isinstance(data,dict):
                raise ValueError("DART filing-list response must be a JSON object")
            status=str(data.get("status",""))
            if status=="013":
                completed=True
                break
            if status!="000":
                raise ValueError(f"DART filing-list API error {status}: {data.get('message','')}")
            total_pages=data.get("total_page")
            if total_pages is not None:
                if isinstance(total_pages, bool) or not str(total_pages).isdigit():
                    raise ValueError("DART total_page is invalid")
                total_pages=int(total_pages)
                if total_pages < 1:
                    raise ValueError("DART total_page is invalid")
            if "list" not in data or not isinstance(data["list"], list):
                raise ValueError("DART filing response must contain a list array")
            rows=data["list"]
            if not rows:
                if total_pages is not None and page < total_pages:
                    raise RuntimeError("DART filing pagination returned an empty page before the declared final page")
                completed=True
                break
            page_new_records=0
            for row in rows:
                if not isinstance(row,dict): continue
                receipt=str(row.get("rcept_no") or "")
                if not re.fullmatch(r"\d{14}",receipt): continue
                if receipt in seen: continue
                seen.add(receipt)
                page_new_records+=1
                results.append({
                    "receipt_number":receipt,
                    "corp_code":corp_code,
                    "report_name":str(row.get("report_nm") or ""),
                    "filing_date":str(row.get("rcept_dt") or ""),
                    "source_url":f"https://opendart.fss.or.kr/api/document.xml?rcept_no={receipt}",
                })
            if total_pages is not None:
                if page < total_pages and page_new_records == 0:
                    raise RuntimeError("DART filing pagination repeated a page without new receipt records")
                if page>=total_pages:
                    completed=True
                    break
            elif len(rows)<page_size:
                completed=True
                break
        if not completed:
            raise RuntimeError("DART filing pagination page limit reached; results may be incomplete")
        return tuple(results)


    def download_filing_document(self,receipt_number: str) -> bytes:
        """Download one DART filing archive by its 14-digit receipt number."""
        import re
        from io import BytesIO
        from zipfile import ZipFile,BadZipFile
        from urllib.parse import urlencode
        from urllib.request import Request,urlopen
        if not isinstance(receipt_number,str) or not re.fullmatch(r"\d{14}",receipt_number):
            raise ValueError("DART receipt number must contain 14 digits")
        request=Request("https://opendart.fss.or.kr/api/document.xml?"+
            urlencode({"crtfc_key":self.api_key,"rcept_no":receipt_number}),
            headers={"User-Agent":"V36 biotech scanner"})
        response=(self.opener or urlopen)(request,timeout=self.timeout)
        try:
            payload=response.read(self.max_archive_bytes+1)
        finally:
            close=getattr(response,"close",None)
            if callable(close): close()
        if len(payload)>self.max_archive_bytes:
            raise ValueError("DART filing archive exceeds configured size limit")
        try:
            with ZipFile(BytesIO(payload)) as archive:
                if sum(item.file_size for item in archive.infolist())>self.max_archive_bytes:
                    raise ValueError("DART expanded filing archive exceeds configured size limit")
                if archive.testzip() is not None:
                    raise ValueError("DART filing archive failed CRC validation")
        except BadZipFile as exc:
            raise ValueError("DART filing response is not a valid ZIP archive") from exc
        return payload


    def download_filing_xbrl_members(self,receipt_number: str) -> dict[str,bytes]:
        """Safely extract XML/XBRL members from one downloaded DART filing archive."""
        from .dart_documents import extract_dart_xbrl_members
        payload=self.download_filing_document(receipt_number)
        return extract_dart_xbrl_members(
            payload,
            max_expanded_bytes=self.max_archive_bytes,
            max_member_bytes=min(self.max_archive_bytes,25_000_000),
        )

    def parse_filing_xbrl(self,receipt_number: str,retrieved_at=None):
        """Parse XBRL/XML members while retaining DART filing provenance."""
        from .dart_documents import parse_dart_xbrl_members
        members=self.download_filing_xbrl_members(receipt_number)
        return parse_dart_xbrl_members(members,receipt_number,retrieved_at)
