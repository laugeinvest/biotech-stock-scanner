"""Rate-conscious read-only SEC EDGAR client for V36."""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import time
from typing import Any, Callable

import requests

from v36.sec_financials import extract_financial_snapshot


class SecRequestError(RuntimeError):
    pass


class SecEdgarClient:
    """Fetch official submissions and Company Facts JSON with bounded retries.

    Supply a descriptive User-Agent containing an application name and contact
    email. This client is read-only and never submits filings.
    """

    def __init__(self, user_agent: str, *, timeout: int = 30,
                 max_retries: int = 3, min_interval_seconds: float = 0.12,
                 session: Any | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        if not isinstance(user_agent, str) or "@" not in user_agent or len(user_agent.strip()) < 8:
            raise ValueError("SEC User-Agent must identify the application and include a contact email")
        if timeout <= 0 or max_retries < 0 or min_interval_seconds < 0:
            raise ValueError("timeout must be positive; retries and interval cannot be negative")
        self.timeout = timeout
        self.max_retries = max_retries
        self.min_interval_seconds = min_interval_seconds
        self.session = session or requests.Session()
        self.session.headers.update({
            "User-Agent": user_agent.strip(),
            "Accept-Encoding": "gzip, deflate",
            "Accept": "application/json",
        })
        self._sleep = sleep
        self._last_request_at: float | None = None

    def _get_json(self, url: str) -> dict[str, Any]:
        for attempt in range(self.max_retries + 1):
            if self._last_request_at is not None:
                elapsed = time.monotonic() - self._last_request_at
                wait = self.min_interval_seconds - elapsed
                if wait > 0:
                    self._sleep(wait)
            self._last_request_at = time.monotonic()
            try:
                response = self.session.get(url, timeout=self.timeout)
            except requests.RequestException as exc:
                if attempt >= self.max_retries:
                    raise SecRequestError(f"SEC request failed after retries: {exc}") from exc
                self._sleep(min(2 ** attempt, 8))
                continue

            status = response.status_code
            if status == 429 or status in (500, 502, 503, 504):
                if attempt >= self.max_retries:
                    raise SecRequestError(f"SEC returned HTTP {status} after retries")
                retry_after = response.headers.get("Retry-After")
                delay = None
                if retry_after:
                    try:
                        delay = max(0.0, float(retry_after))
                    except ValueError:
                        try:
                            parsed = parsedate_to_datetime(retry_after)
                            delay = max(0.0, (parsed - datetime.now(timezone.utc)).total_seconds())
                        except (TypeError, ValueError, OverflowError):
                            delay = None
                self._sleep(delay if delay is not None else min(2 ** attempt, 8))
                continue
            if status < 200 or status >= 300:
                raise SecRequestError(f"SEC returned non-retryable HTTP {status}")
            try:
                payload = response.json()
            except (ValueError, requests.JSONDecodeError) as exc:
                raise SecRequestError("SEC response was not valid JSON") from exc
            if not isinstance(payload, dict):
                raise SecRequestError("SEC JSON response must be an object")
            return payload
        raise SecRequestError("SEC request exhausted retries")

    @staticmethod
    def _cik(value: str | int) -> str:
        raw = str(value).strip()
        if not raw.isdigit() or len(raw) > 10:
            raise ValueError("CIK must contain 1 to 10 digits")
        return raw.zfill(10)

    def submissions(self, cik: str | int) -> dict[str, Any]:
        return self._get_json(f"https://data.sec.gov/submissions/CIK{self._cik(cik)}.json")

    def companyfacts(self, cik: str | int) -> dict[str, Any]:
        return self._get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{self._cik(cik)}.json")

    def financial_snapshot(self, cik: str | int):
        """Fetch current Company Facts and extract a matched historical snapshot."""
        return extract_financial_snapshot(self.companyfacts(cik))


    @staticmethod
    def periodic_filing_records(submissions: dict[str, Any]) -> list[dict[str, Any]]:
        """Return recent periodic filing metadata, newest first."""
        recent = submissions.get("filings", {}).get("recent", {}) if isinstance(submissions, dict) else {}
        if not isinstance(recent, dict):
            raise ValueError("invalid SEC submissions payload")
        forms = recent.get("form", [])
        filed_dates = recent.get("filingDate", [])
        accessions = recent.get("accessionNumber", [])
        primary_docs = recent.get("primaryDocument", [])
        report_dates = recent.get("reportDate", [])
        records = []
        for index, form in enumerate(forms):
            if form not in {"10-Q", "10-K", "20-F", "40-F"}:
                continue
            filed = filed_dates[index] if index < len(filed_dates) else None
            accession = accessions[index] if index < len(accessions) else None
            primary = primary_docs[index] if index < len(primary_docs) else None
            if not isinstance(filed, str) or not isinstance(accession, str) or not isinstance(primary, str):
                continue
            if not primary or "/" in primary or "\\\\" in primary:
                continue
            records.append({
                "form": form,
                "filing_date": filed,
                "accession": accession,
                "report_date": report_dates[index] if index < len(report_dates) else None,
                "primary_document": primary,
            })
        return sorted(records, key=lambda row: (row["filing_date"], row["form"]), reverse=True)

    @staticmethod
    def latest_periodic_filing_record(submissions: dict[str, Any]) -> dict[str, Any]:
        """Return metadata for the latest periodic filing in SEC Submissions."""
        records = SecEdgarClient.periodic_filing_records(submissions)
        if not records:
            raise LookupError("no periodic filing with primary document in SEC submissions")
        return records[0]

    def filing_document_url(self, cik: str | int, accession: str, primary_document: str) -> str:
        cik_number = str(int(self._cik(cik)))
        if not isinstance(accession, str) or not accession.replace("-", "").isdigit():
            raise ValueError("invalid SEC accession number")
        if (not isinstance(primary_document, str) or not primary_document or
                "/" in primary_document or "\\\\" in primary_document or
                primary_document in {".", ".."}):
            raise ValueError("invalid SEC primary document filename")
        accession_path = accession.replace("-", "")
        return (f"https://www.sec.gov/Archives/edgar/data/{cik_number}/"
                f"{accession_path}/{primary_document}")

    def filing_document(self, cik: str | int, filing: dict[str, Any]) -> str:
        """Download the primary HTML filing document for a known SEC submission."""
        url = self.filing_document_url(cik, filing["accession"], filing["primary_document"])
        for attempt in range(self.max_retries + 1):
            if self._last_request_at is not None:
                elapsed = time.monotonic() - self._last_request_at
                wait = self.min_interval_seconds - elapsed
                if wait > 0:
                    self._sleep(wait)
            self._last_request_at = time.monotonic()
            try:
                response = self.session.get(url, timeout=self.timeout)
            except requests.RequestException as exc:
                if attempt >= self.max_retries:
                    raise SecRequestError(f"SEC filing download failed: {exc}") from exc
                self._sleep(min(2 ** attempt, 8))
                continue
            if response.status_code in (429, 500, 502, 503, 504):
                if attempt >= self.max_retries:
                    raise SecRequestError(f"SEC filing returned HTTP {response.status_code}")
                self._sleep(min(2 ** attempt, 8))
                continue
            if response.status_code < 200 or response.status_code >= 300:
                raise SecRequestError(f"SEC filing returned non-retryable HTTP {response.status_code}")
            body = getattr(response, "text", "")
            if not isinstance(body, str) or not body.strip():
                raise SecRequestError("SEC filing document was empty")
            return body
        raise SecRequestError("SEC filing download exhausted retries")
