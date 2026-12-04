"""Regional issuer and disclosure connectors.

UK: Companies House official REST API (API key required).
Canada: SEDAR+ public portal discovery link only; no supported public API is
documented by the CSA help material. Do not scrape authenticated UI endpoints.
Australia: ASX public announcements discovery link only; bulk/commercial feed
access is governed by ASX data products and terms.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote, urlencode
import requests


@dataclass
class CompaniesHouseClient:
    api_key: str
    timeout: int = 30

    def __post_init__(self):
        if not self.api_key:
            raise ValueError("COMPANIES_HOUSE_API_KEY is required")
        self.session = requests.Session()
        self.session.auth = (self.api_key, "")

    def _get(self, path: str, params: dict | None = None) -> dict:
        response = self.session.get(
            "https://api.company-information.service.gov.uk" + path,
            params=params, timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def search_companies(self, query: str, items_per_page: int = 20) -> list[dict]:
        payload = self._get("/search/companies", {
            "q": query, "items_per_page": min(max(int(items_per_page), 1), 100)})
        return payload.get("items", []) or []

    def company_profile(self, company_number: str) -> dict:
        return self._get("/company/" + quote(company_number, safe=""))

    def filing_history(self, company_number: str, items_per_page: int = 100) -> list[dict]:
        payload = self._get("/company/" + quote(company_number, safe="") + "/filing-history",
                            {"items_per_page": min(max(int(items_per_page), 1), 100)})
        return payload.get("items", []) or []

    @staticmethod
    def normalize_issuer(profile: dict) -> dict:
        # Company number is the authoritative Companies House identifier.
        return {
            "issuer_id": ("GB:CH:" + str(profile.get("company_number"))
                          if profile.get("company_number") else None),
            "legal_name": profile.get("company_name"),
            "company_number": profile.get("company_number"),
            "company_status": profile.get("company_status"),
            "jurisdiction": profile.get("jurisdiction"),
            "sic_codes": profile.get("sic_codes", []) or [],
            "source_url": ("https://find-and-update.company-information.service.gov.uk/company/"
                           + str(profile.get("company_number")))
                          if profile.get("company_number") else None,
        }


def sedar_public_profile_search_url(query: str) -> str:
    """Return the official SEDAR+ public discovery entry point.

    The CSA public help documents portal search, but does not document a
    stable unauthenticated machine API. This deliberately does not invent one.
    """
    base = "https://www.sedarplus.ca/landingpage/"
    return base + ("?search=" + quote(query) if query else "")


def asx_announcement_search_url(query: str) -> str:
    """Return ASX's official public announcements discovery page.

    ASX's complete real-time ComNews feed is a separately provisioned data
    product; the public search UI is not represented as a bulk API here.
    """
    base = "https://www.asx.com.au/markets/trade-our-cash-market/announcements.api"
    return base + ("?" + urlencode({"search": query}) if query else "")
