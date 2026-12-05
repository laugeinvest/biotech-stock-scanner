"""Read-only SEC EDGAR company universe adapter.

Uses the SEC's public company_tickers_exchange.json file. This is a discovery
universe, not proof of current listing status or biotech classification.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
import time
from urllib.request import Request, urlopen

from .adapters import AdapterBatch
from .issuers import Issuer, Listing

COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"


class SecEdgarAdapter:
    source_name = "SEC EDGAR company_tickers_exchange"
    market = "US"

    def __init__(self, user_agent: str | None = None, opener=None, min_interval: float = 0.125):
        self.user_agent = (user_agent or os.getenv("SEC_USER_AGENT", "")).strip()
        if not self.user_agent or "@" not in self.user_agent:
            raise ValueError("Set SEC_USER_AGENT to an identifying name and monitored contact email")
        if min_interval < 0.1:
            raise ValueError("min_interval must be at least 0.1 seconds to stay within SEC's 10 req/s ceiling")
        self.opener = opener or urlopen
        self.min_interval = min_interval
        self._last_request = 0.0

    def _get_json(self, url: str):
        wait = self.min_interval - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        request = Request(url, headers={
            "User-Agent": self.user_agent,
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
        })
        try:
            with self.opener(request, timeout=30) as response:
                payload = response.read()
        finally:
            self._last_request = time.monotonic()
        return json.loads(payload.decode("utf-8"))

    @staticmethod
    def _rows(payload):
        if isinstance(payload, dict) and "data" in payload:
            return payload["data"]
        if isinstance(payload, dict):
            return list(payload.values())
        if isinstance(payload, list):
            return payload
        raise ValueError("Unexpected SEC company ticker payload shape")

    def fetch_issuers(self) -> AdapterBatch:
        payload = self._get_json(COMPANY_TICKERS_URL)
        grouped = defaultdict(list)
        warnings = []
        for row in self._rows(payload):
            if isinstance(row, dict):
                cik, name = row.get("cik"), row.get("name")
                ticker, exchange = row.get("ticker"), row.get("exchange")
            elif isinstance(row, (list, tuple)) and len(row) >= 4:
                cik, name, ticker, exchange = row[:4]
            else:
                warnings.append("Skipped malformed SEC company ticker row")
                continue
            try:
                cik_int = int(cik)
            except (TypeError, ValueError):
                warnings.append("Skipped SEC row with invalid CIK")
                continue
            if cik_int <= 0 or not name or not ticker or not exchange:
                warnings.append("Skipped SEC row missing CIK, name, ticker or exchange")
                continue
            grouped[cik_int].append((str(name).strip(), str(ticker).strip(), str(exchange).strip()))

        issuers = []
        for cik, records in sorted(grouped.items()):
            # SEC ticker association data does not establish legal domicile.
            # ZZ means unknown; US identifies the listing market, not issuer domicile.
            records = sorted(set(records), key=lambda item: (item[2].upper(), item[1].upper()))
            display_name = records[0][0]
            listings = tuple(
                Listing(ticker=ticker, exchange=exchange, country="US", currency="USD",
                        is_primary=(index == 0))
                for index, (_, ticker, exchange) in enumerate(records)
            )
            issuers.append(Issuer(
                issuer_id=f"sec-cik-{cik:010d}",
                legal_name=display_name,
                domicile="ZZ",
                listings=listings,
                aliases=tuple(sorted({name for name, _, _ in records if name != display_name})),
            ))

        return AdapterBatch(
            source_name=self.source_name,
            market=self.market,
            retrieved_at=datetime.now(timezone.utc),
            source_url=COMPANY_TICKERS_URL,
            issuers=tuple(issuers),
            warnings=tuple(warnings + ["Issuer domicile is unknown (ZZ) unless separately verified",
                                       "SEC ticker associations are discovery data and may be incomplete or stale"]),
        )
