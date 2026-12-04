"""Public ESEF filing-index adapter for filings.xbrl.org.

This is a discovery source, not a complete replacement for national OAMs.
The index itself documents coverage gaps and delayed ingestion.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse
import requests


BASE_URL = "https://filings.xbrl.org"


@dataclass
class ESEFIndexClient:
    timeout: int = 45
    user_agent: str = "V35 Global Biotech Scanner (public research contact via repository)"

    def __post_init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        })

    def fetch_year_index(self, year: int) -> dict | list:
        if year < 2000 or year > 2100:
            raise ValueError("year is outside supported reporting range")
        response = self.session.get(
            f"{BASE_URL}/indexes/filings-{year}.json",
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, (dict, list)):
            raise ValueError("ESEF filing index must be a JSON object or array")
        return payload

    @staticmethod
    def records(payload: dict | list) -> list[dict]:
        """Extract JSON:API filing records and attach related entity attributes."""
        if isinstance(payload, list):
            rows = payload
            included = []
        else:
            rows = payload.get("data")
            if rows is None:
                for key in ("filings", "results", "items"):
                    if isinstance(payload.get(key), list):
                        rows = payload[key]
                        break
            if not isinstance(rows, list):
                raise ValueError("ESEF index has no recognized filing collection")
            included = payload.get("included", []) or []
        entities = {
            str(item.get("id")): item
            for item in included
            if isinstance(item, dict) and item.get("type") == "entity"
        }
        result = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            item = dict(row)
            relationships = row.get("relationships") or {}
            entity_ref = (relationships.get("entity") or {}).get("data") or {}
            entity = entities.get(str(entity_ref.get("id")))
            if entity:
                item["entity_attributes"] = entity.get("attributes") or {}
            result.append(item)
        return result

    @staticmethod
    def normalize_filing(row: dict) -> dict:
        attrs = row.get("attributes") if isinstance(row.get("attributes"), dict) else {}
        entity = row.get("entity_attributes") if isinstance(row.get("entity_attributes"), dict) else {}
        merged = {**entity, **attrs, **row}
        def first(*keys):
            for key in keys:
                value = merged.get(key)
                if value not in (None, ""):
                    return value
            return None
        return {
            "filing_id": first("id", "filing_id", "identifier"),
            "lei": first("lei", "identifier"),
            "entity_name": first("name", "entity_name", "entity_name"),
            "country": first("country", "country_code"),
            "reporting_period_end": first("period_end", "period", "reporting_period_end"),
            "filing_system": first("filing_system", "system"),
            "published": first("published", "date_published"),
            "package_url": first("package_url", "package"),
            "xhtml_url": first("xhtml_url", "report_url", "xhtml"),
            "json_url": first("json_url", "report_json_url"),
        }

    def download_url(self, url: str) -> bytes:
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in {
            "filings.xbrl.org", "www.filings.xbrl.org"
        }:
            raise ValueError("ESEF download URL must be HTTPS on filings.xbrl.org")
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        return response.content
