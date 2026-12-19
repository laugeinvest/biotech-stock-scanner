"""Read-only SEC EDGAR company universe adapter."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone

from .adapters import AdapterBatch
from .issuers import Issuer, Listing
from .sec_http import sec_get_json, sec_user_agent

COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"


class SecEdgarAdapter:
    source_name = "SEC EDGAR company_tickers_exchange"
    market = "US"

    def __init__(self, user_agent=None, opener=None, min_interval=0.125):
        self.user_agent = sec_user_agent(user_agent)
        if min_interval < 0.1:
            raise ValueError("SEC request interval must be at least 0.1 seconds")
        self.opener = opener
        self.min_interval = min_interval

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
        payload = sec_get_json(
            COMPANY_TICKERS_URL, self.user_agent, self.opener, self.min_interval
        )
        grouped = defaultdict(list)
        skipped = Counter()
        for row in self._rows(payload):
            if isinstance(row, dict):
                cik, name, ticker, exchange = (
                    row.get("cik"), row.get("name"),
                    row.get("ticker"), row.get("exchange"),
                )
            elif isinstance(row, (list, tuple)) and len(row) >= 4:
                cik, name, ticker, exchange = row[:4]
            else:
                skipped["malformed rows"] += 1
                continue
            try:
                cik_int = int(cik)
            except (TypeError, ValueError):
                skipped["invalid CIK"] += 1
                continue
            if cik_int <= 0 or not name or not ticker or not exchange:
                skipped["missing CIK, name, ticker or exchange"] += 1
                continue
            grouped[cik_int].append(
                (str(name).strip(), str(ticker).strip(), str(exchange).strip())
            )

        issuers = []
        for cik, records in sorted(grouped.items()):
            records = sorted(set(records), key=lambda item: (item[2].upper(), item[1].upper()))
            display_name = records[0][0]
            listings = tuple(
                Listing(
                    ticker=ticker,
                    exchange=exchange,
                    country="US",
                    currency="USD",
                    is_primary=(index == 0),
                )
                for index, (_, ticker, exchange) in enumerate(records)
            )
            issuers.append(
                Issuer(
                    issuer_id=f"sec-cik-{cik:010d}",
                    legal_name=display_name,
                    domicile="ZZ",
                    listings=listings,
                    aliases=tuple(sorted({
                        name for name, _, _ in records if name != display_name
                    })),
                )
            )

        warnings = [
            f"Skipped {count} SEC row(s) with {reason}"
            for reason, count in sorted(skipped.items())
        ]
        warnings.extend([
            "Issuer domicile is unknown (ZZ) unless separately verified",
            "SEC ticker associations are discovery data and may be incomplete or stale",
        ])
        return AdapterBatch(
            self.source_name,
            self.market,
            datetime.now(timezone.utc),
            COMPANY_TICKERS_URL,
            tuple(issuers),
            tuple(warnings),
        )
