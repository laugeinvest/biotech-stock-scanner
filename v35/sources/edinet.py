"""Japan FSA EDINET API v2 adapter.

EDINET's document-list endpoint is date-based. This adapter deliberately does not
pretend that the API provides a direct issuer-wide search endpoint.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from io import BytesIO
import csv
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

    @staticmethod
    def to_issuer_records(rows: list[dict], filing_date: date,
                          retrieved_at: str | None = None):
        """Convert EDINET filing metadata into issuer/listing seed records.

        Japan Corporate Number is preferred for cross-registry identity;
        EDINET filer code is retained as a secondary identifier. EDINET
        security codes are retained as security identifiers, not promoted
        to exchange MICs or assumed to be ordinary-share tickers.
        """
        from datetime import datetime, timezone
        from v35.core import Issuer, Listing, SourceEvidence
        from v35.identity import IssuerIdentifiers
        from v35.universe import IssuerRecord

        retrieved_at = retrieved_at or datetime.now(timezone.utc).isoformat()
        source_url = ("https://api.edinet-fsa.go.jp/api/v2/documents.json"
                      f"?date={filing_date.isoformat()}&type=2")
        records = []
        for row in rows:
            name = str(row.get("filer_name") or "").strip()
            edinet_code = str(row.get("issuer_edinet_code") or row.get("edinet_code") or "").strip()
            corporate_number = str(row.get("corporate_number") or "").strip()
            security_code = str(row.get("security_code") or "").strip()
            if not name or not (edinet_code or corporate_number) or not security_code:
                continue
            identifiers = IssuerIdentifiers(
                country_code="JP",
                edinet_code=edinet_code or None,
                japan_corporate_number=corporate_number or None,
            )
            # canonical_issuer_key enforces 13-digit JCN validity when present.
            from v35.identity import IdentityError, canonical_issuer_key
            try:
                issuer_id = canonical_issuer_key(identifiers)
            except IdentityError:
                continue
            issuer = Issuer(
                issuer_id=issuer_id,
                legal_name=name,
                country_code="JP",
                primary_ticker=security_code,
            )
            listing = Listing(
                issuer_id=issuer_id,
                ticker=security_code,
                exchange_mic=None,
                country_code="JP",
                currency="JPY",
                listing_type="EDINET_SECURITY_CODE",
                is_primary=False,
            )
            evidence = SourceEvidence(
                source_name="Japan FSA EDINET API v2",
                source_url=source_url,
                retrieved_at=retrieved_at,
                document_type="EDINET_FILING_METADATA",
                excerpt=str(row.get("document_description") or row.get("document_type_code") or "")[:500],
            )
            records.append(IssuerRecord(issuer, identifiers, listing, evidence))
        return records


    @staticmethod
    def parse_xbrl_csv_zip(data: bytes) -> list[dict[str, str]]:
        """Parse EDINET type=5 XBRL-to-CSV ZIP output (UTF-16, tab-delimited)."""
        try:
            with ZipFile(BytesIO(data)) as archive:
                bad_member = archive.testzip()
                if bad_member is not None:
                    raise RuntimeError(f"EDINET CSV ZIP failed CRC validation: {bad_member}")
                names = [
                    name for name in archive.namelist()
                    if name.lower().endswith(".csv")
                    and ("xbrl_to_csv" in name.lower() or "/" not in name)
                ]
                if not names:
                    raise RuntimeError("EDINET CSV ZIP contains no XBRL_TO_CSV CSV file")
                parsed = []
                for name in sorted(names):
                    raw = archive.read(name)
                    try:
                        decoded = raw.decode("utf-16")
                    except UnicodeError as exc:
                        raise RuntimeError(f"EDINET CSV is not valid UTF-16: {name}") from exc
                    reader = csv.DictReader(decoded.splitlines(), delimiter="\\t")
                    if not reader.fieldnames:
                        continue
                    for row in reader:
                        parsed.append({
                            str(key).strip(): (value or "").strip()
                            for key, value in row.items() if key is not None
                        })
                return parsed
        except BadZipFile as exc:
            raise RuntimeError("EDINET CSV response was not a valid ZIP archive") from exc
