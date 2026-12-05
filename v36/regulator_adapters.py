"""Adapter wrappers that connect concrete regulator clients to the common runner."""
from __future__ import annotations
from datetime import date,datetime,timezone
from .adapters import AdapterBatch
from .dart import DartClient
from .edinet import EdinetClient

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
