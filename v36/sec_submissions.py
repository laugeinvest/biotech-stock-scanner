"""SEC EDGAR submissions-history reader for a known CIK.

Filing archive URLs use the unpadded numeric CIK path and full accession number.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from .sec_http import sec_get_json, sec_user_agent

@dataclass(frozen=True)
class SecFiling:
    cik: str
    accession_number: str
    form: str
    filing_date: str
    primary_document: str
    primary_doc_url: str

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
        for accession,form,filing_date,document in zip(*(recent.get(key,[]) for key in columns)):
            accession_path=accession.replace("-","")
            doc_url=f"https://www.sec.gov/Archives/edgar/data/{int(normalized)}/{accession_path}/{document}"
            filings.append(SecFiling(normalized,accession,form,filing_date,document,doc_url))
        former=payload.get("formerNames",[])
        former_names=tuple(sorted({str(item.get("name","")).strip() for item in former if item.get("name")}))
        sic=payload.get("sic")
        return SecSubmissions(normalized,str(payload.get("name","")),former_names,
            tuple(payload.get("exchanges",[]) or []),tuple(payload.get("tickers",[]) or []),
            datetime.now(timezone.utc),url,tuple(filings),
            str(sic).zfill(4) if sic is not None and str(sic).isdigit() else None,payload.get("sicDescription"))
