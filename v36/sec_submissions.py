"""SEC EDGAR submissions-history reader for a known CIK.

The SEC submissions endpoint exposes recent filings inline and older filing-history
shards as separate JSON documents. This module records shard references without
silently treating them as fetched or reconciled filing data.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import quote
import re
from .sec_http import sec_get_document, sec_get_json, sec_user_agent

_ACCESSION = re.compile(r"^\d{10}-\d{2}-\d{6}$")


def _primary_document_url(cik: str, accession: str, document: object) -> str:
    """Build an SEC archive URL from one validated, encoded path segment.

    SEC primaryDocument values are filenames, not pre-escaped URLs. Permit
    ordinary filename punctuation and spaces, but never path separators,
    control characters, or dot-segments. Percent-encode the complete segment
    so characters such as spaces, '#', and '?' cannot change URL structure.
    """
    if not isinstance(document, str) or not document or document in (".", ".."):
        raise ValueError("Unsafe SEC primary document name")
    if "/" in document or "\\" in document or any(ord(char) < 32 or ord(char) == 127 for char in document):
        raise ValueError("Unsafe SEC primary document name")
    accession_path = accession.replace("-", "")
    encoded_document = quote(document, safe="._-")
    return (
        f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
        f"{accession_path}/{encoded_document}"
    )


@dataclass(frozen=True)
class SecFiling:
    cik: str
    accession_number: str
    form: str
    filing_date: str
    primary_document: str
    primary_doc_url: str


@dataclass(frozen=True)
class SecHistoryFile:
    name: str
    filing_count: int
    filing_from: str
    filing_to: str
    source_url: str


@dataclass(frozen=True)
class SecHistoryFetch:
    filings: tuple[SecFiling, ...]
    skipped_primary_documents: int = 0


@dataclass(frozen=True)
class SecSubmissions:
    cik: str
    company_name: str
    former_names: tuple[str, ...]
    exchanges: tuple[str, ...]
    tickers: tuple[str, ...]
    retrieved_at: datetime
    source_url: str
    recent_filings: tuple[SecFiling, ...]
    sic: str | None = None
    sic_description: str | None = None
    older_history_files: tuple[SecHistoryFile, ...] = ()
    skipped_primary_documents: int = 0


class SecSubmissionsClient:
    def __init__(self,user_agent=None,opener=None,min_interval=0.125):
        self.user_agent=sec_user_agent(user_agent)
        if min_interval < 0.1: raise ValueError("SEC request interval must be at least 0.1 seconds")
        self.opener=opener
        self.min_interval=min_interval

    def fetch(self,cik: str | int) -> SecSubmissions:
        digits=str(cik).strip()
        if not digits.isdigit() or not 1<=int(digits)<=9999999999:
            raise ValueError("CIK must be a positive integer with at most 10 digits")
        normalized=f"{int(digits):010d}"
        url=f"https://data.sec.gov/submissions/CIK{normalized}.json"
        payload=sec_get_json(url,self.user_agent,self.opener,self.min_interval)
        recent=payload.get("filings",{}).get("recent",{})
        columns=("accessionNumber","form","filingDate","primaryDocument")
        lengths=[len(recent.get(key,[])) for key in columns]
        if len(set(lengths))>1: raise ValueError("SEC recent filing columns have inconsistent lengths")
        filings=[]
        skipped_primary_documents = 0
        for accession,form,filing_date,document in zip(*(recent.get(key,[]) for key in columns)):
            if not isinstance(accession,str) or not _ACCESSION.fullmatch(accession):
                raise ValueError("Invalid SEC accession number")
            if not isinstance(form,str) or not form.strip():
                raise ValueError("SEC filing form must be a non-empty string")
            try:
                doc_url = _primary_document_url(normalized, accession, document)
            except ValueError:
                # One unsafe/malformed filename must not discard otherwise valid
                # submissions metadata or sibling filings. Preserve an explicit
                # partial-coverage count for downstream reporting.
                skipped_primary_documents += 1
                continue
            filings.append(SecFiling(normalized,accession,form,filing_date,document,doc_url))

        older=[]
        for item in payload.get("filings",{}).get("files",[]) or []:
            name=item.get("name")
            if not isinstance(name,str) or not re.fullmatch(rf"CIK{normalized}-submissions-\d{{3}}\.json",name):
                continue
            count=item.get("filingCount",0)
            if not isinstance(count,int) or count<0:
                continue
            older.append(SecHistoryFile(name,count,str(item.get("filingFrom","")),
                str(item.get("filingTo","")),f"https://data.sec.gov/submissions/{name}"))

        former=payload.get("formerNames",[])
        former_names=tuple(sorted({str(item.get("name","")).strip() for item in former if item.get("name")}))
        sic=payload.get("sic")
        return SecSubmissions(normalized,str(payload.get("name","")),former_names,
            tuple(payload.get("exchanges",[]) or []),tuple(payload.get("tickers",[]) or []),
            datetime.now(timezone.utc),url,tuple(filings),
            str(sic).zfill(4) if sic is not None and str(sic).isdigit() else None,
            payload.get("sicDescription"),tuple(older),skipped_primary_documents)

    def fetch_primary_document(self, filing: SecFiling) -> bytes:
        """Fetch the exact primary document represented by a validated filing row.

        Rebuild the archive URL from the filing identity before network access. This
        prevents a caller-supplied SecFiling with a forged URL from crossing the SEC
        transport boundary.
        """
        if not isinstance(filing, SecFiling):
            raise TypeError("filing must be a SecFiling")
        if (
            not isinstance(filing.cik, str)
            or not filing.cik.isdigit()
            or len(filing.cik) != 10
            or not _ACCESSION.fullmatch(filing.accession_number)
            or filing.accession_number[:10] != filing.cik
        ):
            raise ValueError("Invalid SEC filing identity")
        expected_url = _primary_document_url(
            filing.cik, filing.accession_number, filing.primary_document
        )
        if filing.primary_doc_url != expected_url:
            raise ValueError("SEC primary document URL does not match filing identity")
        return sec_get_document(
            expected_url, self.user_agent, self.opener, self.min_interval
        )

    def fetch_history_file(self, cik: str | int, history_file: SecHistoryFile) -> SecHistoryFetch:
        """Fetch one validated SEC older-history shard and parse its filing rows."""
        digits=str(cik).strip()
        if not digits.isdigit() or not 1<=int(digits)<=9999999999:
            raise ValueError("CIK must be a positive integer with at most 10 digits")
        normalized=f"{int(digits):010d}"
        expected=re.fullmatch(rf"CIK{normalized}-submissions-\d{{3}}\.json",history_file.name)
        if not expected or history_file.source_url != f"https://data.sec.gov/submissions/{history_file.name}":
            raise ValueError("History shard does not belong to this CIK or has an invalid source URL")
        payload=sec_get_json(history_file.source_url,self.user_agent,self.opener,self.min_interval)
        columns=("accessionNumber","form","filingDate","primaryDocument")
        recent=payload.get("filings",payload).get("recent",payload.get("filings",payload))
        lengths=[len(recent.get(key,[])) for key in columns]
        if len(set(lengths))>1:
            raise ValueError("SEC history filing columns have inconsistent lengths")
        filings=[]
        skipped_primary_documents = 0
        for accession,form,filing_date,document in zip(*(recent.get(key,[]) for key in columns)):
            if not isinstance(accession,str) or not _ACCESSION.fullmatch(accession):
                raise ValueError("Invalid SEC accession number in history shard")
            if not isinstance(form,str) or not form.strip():
                raise ValueError("SEC filing form must be a non-empty string")
            try:
                doc_url = _primary_document_url(normalized, accession, document)
            except ValueError:
                # Preserve valid sibling filings while making the coverage loss explicit.
                skipped_primary_documents += 1
                continue
            filings.append(SecFiling(normalized,accession,form,filing_date,document,doc_url))
        return SecHistoryFetch(tuple(filings), skipped_primary_documents)
