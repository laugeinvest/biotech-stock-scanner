"""Adapter wrappers that connect concrete regulator clients to the common runner."""
from __future__ import annotations
from datetime import date,datetime,timezone
from .adapters import AdapterBatch
from .dart import DartClient
from .edinet import EdinetClient
from .dart import DartClient

class EdinetDailyAdapter:
    source_name="Japan FSA EDINET API v2"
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
                                   edinet_filing_date: date | None=None,
                                   sec_user_agent: str | None=None) -> dict:
    """Return zero-argument adapter factories only for credentials supplied at runtime."""
    factories={}
    if isinstance(sec_user_agent,str) and sec_user_agent.strip():
        from .sec_edgar import SecEdgarAdapter
        factories["sec-edgar"]=lambda: SecEdgarAdapter(user_agent=sec_user_agent)
    if isinstance(edinet_api_key,str) and edinet_api_key.strip():
        factories["edinet-jp"]=lambda: EdinetDailyAdapter(
            EdinetClient(edinet_api_key),edinet_filing_date)
    if isinstance(dart_api_key,str) and dart_api_key.strip():
        factories["dart-kr"]=lambda: DartDirectoryAdapter(DartClient(dart_api_key))
    return factories
