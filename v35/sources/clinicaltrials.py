"""ClinicalTrials.gov API v2 adapter with conservative sponsor matching."""
from __future__ import annotations
import requests, re
from difflib import SequenceMatcher

class ClinicalTrialsClient:
    def __init__(self, timeout: int = 30):
        self.timeout = timeout
        self.session = requests.Session()

    def search(self, query: str, page_size: int = 100) -> list[dict]:
        response = self.session.get("https://clinicaltrials.gov/api/v2/studies",
            params={"query.spons": query, "pageSize": min(max(page_size, 1), 1000),
                    "format": "json", "countTotal": "true"}, timeout=self.timeout)
        response.raise_for_status()
        return response.json().get("studies", [])

    @staticmethod
    def sponsor_name(study: dict) -> str:
        org = study.get("protocolSection", {}).get("identificationModule", {}).get("organization", {})
        return str(org.get("fullName") or org.get("name") or "").strip()

    @staticmethod
    def sponsor_match(company_name: str, sponsor: str) -> str:
        norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").casefold())
        a, b = norm(company_name), norm(sponsor)
        if not a or not b: return "UNKNOWN"
        if a == b: return "EXACT"
        if len(a) >= 8 and (a in b or b in a): return "STRONG_NAME_OVERLAP_REVIEW"
        if SequenceMatcher(None, a, b).ratio() >= 0.92: return "FUZZY_REVIEW_REQUIRED"
        return "NO_MATCH"

    @staticmethod
    def normalize(study: dict) -> dict:
        p = study.get("protocolSection", {})
        ident, design, status = (p.get("identificationModule", {}),
                                 p.get("designModule", {}), p.get("statusModule", {}))
        sponsor = (ident.get("organization") or {}).get("fullName")
        nct = ident.get("nctId", "")
        return {"nct_id": nct, "title": ident.get("briefTitle"), "sponsor": sponsor,
                "phase": ",".join(design.get("phases", []) or []),
                "overall_status": status.get("overallStatus"),
                "start_date": (status.get("startDateStruct") or {}).get("date"),
                "primary_completion_date": (status.get("primaryCompletionDateStruct") or {}).get("date"),
                "url": "https://clinicaltrials.gov/study/" + str(nct)}
