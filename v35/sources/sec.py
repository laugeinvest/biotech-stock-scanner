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

    def company_ticker_universe(self) -> list[dict[str, Any]]:
        """Return SEC's official exchange-listed issuer/security directory.

        This is a US-listed issuer seed universe, not a biotech-only universe.
        Rows retain the SEC exchange label and are not silently classified as
        biotech. Multiple tickers for one CIK remain separate listings.
        """
        raw = self._json("https://www.sec.gov/files/company_tickers_exchange.json")
        rows = raw.get("data", []) if isinstance(raw, dict) else []
        fields = raw.get("fields", []) if isinstance(raw, dict) else []
        if not fields or not rows:
            raise ValueError("SEC company_tickers_exchange.json has no fields or rows")
        result = []
        for row in rows:
            item = dict(zip(fields, row))
            ticker = item.get("ticker")
            cik = item.get("cik")
            title = item.get("name")
            if not ticker or cik is None or not title:
                continue
            result.append({
                "ticker": str(ticker).strip().upper(),
                "cik": str(cik).strip().zfill(10),
                "legal_name": str(title).strip(),
                "exchange": str(item.get("exchange") or "").strip(),
            })
        return result

    @staticmethod
    def to_issuer_records(rows: list[dict[str, Any]], retrieved_at: str | None = None):
        """Convert SEC directory rows to validated V35 issuer/listing records."""
        from datetime import datetime, timezone
        from v35.core import Issuer, Listing, SourceEvidence
        from v35.identity import IssuerIdentifiers
        from v35.universe import IssuerRecord

        retrieved_at = retrieved_at or datetime.now(timezone.utc).isoformat()
        exchange_mics = {
            "Nasdaq": "XNAS",
            "New York Stock Exchange": "XNYS",
            "NYSE American": "XASE",
            "NYSE Arca": "ARCX",
            "Cboe BZX": "BATS",
            "OTC": None,
        }
        records = []
        for row in rows:
            ticker = str(row.get("ticker") or "").strip().upper()
            cik = str(row.get("cik") or "").strip()
            name = str(row.get("legal_name") or row.get("name") or "").strip()
            exchange = str(row.get("exchange") or "").strip()
            if not ticker or not cik or not name:
                continue
            mic = exchange_mics.get(exchange)
            issuer_id = "CIK:" + cik.zfill(10)
            issuer = Issuer(issuer_id, name, "US", cik=cik.zfill(10),
                            primary_exchange=mic, primary_ticker=ticker)
            listing = Listing(issuer_id, ticker, mic, "US", "USD",
                              listing_type="COMMON_EQUITY", is_primary=True)
            evidence = SourceEvidence(
                source_name="SEC EDGAR company_tickers_exchange.json",
                source_url="https://www.sec.gov/files/company_tickers_exchange.json",
                retrieved_at=retrieved_at,
                document_type="OFFICIAL_ISSUER_LISTING_DIRECTORY",
            )
            records.append(IssuerRecord(
                issuer=issuer,
                identifiers=IssuerIdentifiers(country_code="US", cik=cik),
                listing=listing,
                evidence=evidence,
            ))
        return records

    @staticmethod
    def sector_classification(submissions: dict[str, Any]):
        """Classify an SEC submissions record using its SIC as a reviewable hint."""
        from v35.classification import classify_sec_sic
        return classify_sec_sic(
            submissions.get("sic"),
            submissions.get("sicDescription"),
        )
