"""Japan FSA EDINET API v2 adapter.

EDINET's document-list endpoint is date-based. This adapter deliberately does not
pretend that the API provides a direct issuer-wide search endpoint.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from zipfile import ZipFile, BadZipFile
import requests

@dataclass
class EdinetClient:
    subscription_key: str
    timeout: int = 45
    min_interval_seconds: float = 3.5

    def __post_init__(self):
        if not self.subscription_key:
            raise ValueError("EDINET_API_KEY is required; obtain it from the official FSA EDINET service")
        self.session = requests.Session()
        self._last_request = 0.0

    def _get(self, url: str, params: dict) -> requests.Response:
        import time
        wait = self.min_interval_seconds - (time.monotonic() - self._last_request)
        if wait > 0: time.sleep(wait)
        response = self.session.get(url, params={**params, "Subscription-Key": self.subscription_key},
                                    timeout=self.timeout)
        self._last_request = time.monotonic()
        response.raise_for_status()
        return response

    def list_documents(self, filing_date: date, include_documents: bool = True) -> dict:
        response = self._get("https://api.edinet-fsa.go.jp/api/v2/documents.json",
                             {"date": filing_date.isoformat(), "type": 2 if include_documents else 1})
        payload = response.json()
        metadata = payload.get("metadata", {})
        if str(metadata.get("status", "200")) != "200":
            raise RuntimeError(f"EDINET API returned status {metadata.get('status')}: {metadata.get('message')}")
        return payload

    def download_document(self, doc_id: str, document_type: int = 1) -> bytes:
        if document_type not in {1, 2, 3, 4, 5}:
            raise ValueError("EDINET document type must be 1, 2, 3, 4 or 5")
        response = self._get(f"https://api.edinet-fsa.go.jp/api/v2/documents/{doc_id}",
                             {"type": document_type})
        data = response.content
        try:
            with ZipFile(BytesIO(data)) as archive:
                if archive.testzip() is not None:
                    raise RuntimeError("EDINET ZIP archive failed CRC validation")
        except BadZipFile as exc:
            raise RuntimeError("EDINET document response was not a valid ZIP archive") from exc
        return data

    @staticmethod
    def biotech_filing_candidates(payload: dict) -> list[dict]:
        """Return metadata only; classification/matching must be performed separately."""
        allowed = {"120", "130", "140", "150"}
        rows = []
        for item in payload.get("results", []) or []:
            if str(item.get("docTypeCode", "")) not in allowed:
                continue
            rows.append({
                "doc_id": item.get("docID"),
                "edinet_code": item.get("edinetCode"),
                "issuer_edinet_code": item.get("issuerEdinetCode"),
                "security_code": item.get("secCode"),
                "corporate_number": item.get("JCN"),
                "filer_name": item.get("filerName"),
                "document_type_code": item.get("docTypeCode"),
                "document_description": item.get("docDescription"),
                "period_start": item.get("期間（自）"),
                "period_end": item.get("期間（至）"),
                "xbrl_flag": item.get("xbrlFlag"),
                "csv_flag": item.get("csvFlag"),
            })
        return rows
