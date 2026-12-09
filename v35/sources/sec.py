"""SEC EDGAR adapter using public company tickers and submissions endpoints."""
from __future__ import annotations
import requests
from typing import Any

class SecClient:
    def __init__(self, user_agent: str, timeout: int = 30):
        if not user_agent or "@" not in user_agent:
            raise ValueError("SEC requires a descriptive User-Agent with contact email")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"})

    def _json(self, url: str) -> Any:
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def company_tickers(self) -> dict[str, dict[str, Any]]:
        raw = self._json("https://www.sec.gov/files/company_tickers.json")
        return {str(v["ticker"]).upper(): {"cik": str(v["cik_str"]).zfill(10), "name": v.get("title", "")}
                for v in raw.values() if v.get("ticker") and v.get("cik_str") is not None}

    def submissions(self, cik: str) -> dict[str, Any]:
        return self._json(f"https://data.sec.gov/submissions/CIK{str(cik).zfill(10)}.json")

    def company_facts(self, cik: str) -> dict[str, Any]:
        return self._json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{str(cik).zfill(10)}.json")

    @staticmethod
    def recent_filings(submissions: dict[str, Any], forms: set[str] | None = None) -> list[dict[str, Any]]:
        recent = submissions.get("filings", {}).get("recent", {})
        forms = forms or {"10-K", "10-Q", "8-K", "20-F", "6-K", "S-1", "S-3", "F-1", "F-3", "424B5"}
        rows = []
        cik = str(submissions.get("cik", "")).zfill(10)
        for i, form in enumerate(recent.get("form", [])):
            if form not in forms: continue
            accession, primary = recent["accessionNumber"][i], recent["primaryDocument"][i]
            rows.append({"form": form, "filing_date": recent["filingDate"][i], "accession": accession,
                         "primary_document": primary,
                         "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{primary}"})
        return rows
