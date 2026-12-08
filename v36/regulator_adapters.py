"""Adapter wrappers that connect concrete regulator clients to the common runner."""
from __future__ import annotations
from datetime import date,datetime,timezone
from .adapters import AdapterBatch
from .dart import DartClient
from .companies_house import CompaniesHouseClient
from .issuers import Issuer
from .edinet import EdinetClient

class CompaniesHouseIdentityAdapter:
    """UK corporate-register identity candidates; never asserts an exchange listing."""
    source_name = "UK Companies House company identity"
    market = "GB"

    def __init__(self, client: CompaniesHouseClient, query: str):
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Companies House query is required")
        self.client = client
        self.query = query.strip()

    def fetch_issuers(self) -> AdapterBatch:
        candidates = self.client.search_companies(self.query)
        issuers = tuple(
            Issuer(
                issuer_id=f"gb-companies-house-{item.company_number}",
                legal_name=item.title,
                domicile="GB",
            )
            for item in candidates
        )
        # Preserve the source client's observation time. The common runner may
        # execute with an injected/frozen clock; using wall-clock time here can
        # incorrectly make an otherwise valid batch appear to come from the future.
        retrieved_at = candidates[0].retrieved_at if candidates else datetime.now(timezone.utc)
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise ValueError("Companies House candidate retrieval time must be timezone-aware")
        if any(item.retrieved_at != retrieved_at for item in candidates):
            raise ValueError("Companies House candidates must share one retrieval timestamp")
        return AdapterBatch(
            self.source_name, self.market, retrieved_at,
            "https://api.company-information.service.gov.uk/search/companies",
            issuers, warnings=("Company-register identity only; exchange listing is not verified.",),
            discovered_records=len(candidates),
        )


class EdinetDailyAdapter:
    source_name="Japan FSA EDINET filings"
    market="JP"
    def __init__(self,client: EdinetClient,filing_date: date | None=None):
        self.client=client
        self.filing_date=filing_date
    def fetch_issuers(self) -> AdapterBatch:
        target=self.filing_date or datetime.now(timezone.utc).date()
        return self.client.fetch_batch(target)

class DartDirectoryAdapter:
    source_name="South Korea DART Open API"
    market="KR"
    def __init__(self,client: DartClient):
        self.client=client
    def fetch_issuers(self) -> AdapterBatch:
        return self.client.fetch_batch()


def configured_regulator_factories(edinet_api_key: str | None=None,
                                   dart_api_key: str | None=None,
                                   companies_house_api_key: str | None=None,
                                   companies_house_query: str | None=None,
                                   edinet_filing_date: date | None=None,
                                   sec_user_agent: str | None=None) -> dict:
    """Return zero-argument adapter factories only for credentials supplied at runtime."""
    factories={}
    if isinstance(sec_user_agent,str) and sec_user_agent.strip():
        from .sec_edgar import SecEdgarAdapter
        factories["sec-edgar"]=lambda: SecEdgarAdapter(user_agent=sec_user_agent)
    if isinstance(companies_house_api_key, str) and companies_house_api_key.strip():
        if not isinstance(companies_house_query, str) or not companies_house_query.strip():
            raise ValueError("Companies House query is required when its API key is configured")
        factories["uk-companies-house"] = lambda: CompaniesHouseIdentityAdapter(
            CompaniesHouseClient(companies_house_api_key), companies_house_query)
    if isinstance(edinet_api_key,str) and edinet_api_key.strip():
        factories["edinet-jp"]=lambda: EdinetDailyAdapter(
            EdinetClient(edinet_api_key),edinet_filing_date)
    if isinstance(dart_api_key,str) and dart_api_key.strip():
        factories["dart-kr"]=lambda: DartDirectoryAdapter(DartClient(dart_api_key))
    return factories
