"""SEC EDGAR submissions-history reader for a known CIK."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
import re
import time
from urllib.request import Request, urlopen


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


class SecSubmissionsClient:
    def __init__(self, user_agent: str | None = None, opener=None, min_interval: float = 0.125):
        self.user_agent=(user_agent or os.getenv("SEC_USER_AGENT","")).strip()
        if not self.user_agent or "@" not in self.user_agent:
            raise ValueError("Set SEC_USER_AGENT to an identifying name and monitored contact email")
        if min_interval < 0.1:
            raise ValueError("min_interval must be at least 0.1 seconds")
        self.opener=opener or urlopen
        self.min_interval=min_interval
        self._last_request=0.0

    def fetch(self, cik: str | int) -> SecSubmissions:
        digits=str(cik).strip()
        if not digits.isdigit() or not 1 <= int(digits) <= 9999999999:
            raise ValueError("CIK must be a positive integer with at most 10 digits")
        normalized=f"{int(digits):010d}"
        url=f"https://data.sec.gov/submissions/CIK{normalized}.json"
        wait=self.min_interval-(time.monotonic()-self._last_request)
        if wait>0: time.sleep(wait)
        request=Request(url,headers={"User-Agent":self.user_agent,"Accept":"application/json"})
        try:
            with self.opener(request,timeout=30) as response:
                payload=json.loads(response.read().decode("utf-8"))
        finally:
            self._last_request=time.monotonic()
        recent=payload.get("filings",{}).get("recent",{})
        columns=("accessionNumber","form","filingDate","primaryDocument")
        lengths=[len(recent.get(key,[])) for key in columns]
        if len(set(lengths))>1:
            raise ValueError("SEC recent filing columns have inconsistent lengths")
        filings=[]
        for accession,form,filing_date,document in zip(*(recent.get(key,[]) for key in columns)):
            accession_path=accession.replace("-","")
            doc_url=f"https://www.sec.gov/Archives/edgar/data/{int(normalized)}/{accession_path}/{document}"
            filings.append(SecFiling(normalized,accession,form,filing_date,document,doc_url))
        former=payload.get("formerNames",[])
        former_names=tuple(sorted({str(item.get("name","")).strip() for item in former if item.get("name")}))
        return SecSubmissions(
            cik=normalized,
            company_name=str(payload.get("name","")),
            former_names=former_names,
            exchanges=tuple(payload.get("exchanges",[]) or []),
            tickers=tuple(payload.get("tickers",[]) or []),
            retrieved_at=datetime.now(timezone.utc),
            source_url=url,
            recent_filings=tuple(filings),
        )
