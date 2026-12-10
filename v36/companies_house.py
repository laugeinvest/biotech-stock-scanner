"""Read-only Companies House identity discovery; never asserts exchange listing.

Official API: https://developer-specs.company-information.service.gov.uk/companies-house-public-data-api/reference/search/search-companies
Authentication: runtime API key via HTTP Basic (key as username, blank password).
"""
from __future__ import annotations

import base64
import json
import math
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .adapters import AdapterBatch
from .issuers import Issuer

API_ROOT = "https://api.company-information.service.gov.uk"
SEARCH_PATH = "/search/companies"


class _RejectRedirects(HTTPRedirectHandler):
    """Do not forward Companies House API credentials across redirects."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class CompaniesHouseCandidate:
    company_number: str
    title: str
    company_status: str | None
    company_type: str | None
    company_profile_url: str
    source_url: str
    retrieved_at: datetime


class CompaniesHouseClient:
    """Bounded GET-only search client. API credentials are injected at runtime."""

    def __init__(
        self, api_key: str, *, timeout: float = 15.0, max_pages: int = 2,
        page_size: int = 100, max_response_bytes: int = 2_000_000,
        retry_attempts: int = 2, retry_max_seconds: float = 8.0,
        opener=None, sleep=time.sleep,
    ):
        if not isinstance(api_key, str) or not api_key.strip() or any(c in api_key for c in "\r\n"):
            raise ValueError("Companies House API key is required as a runtime secret")
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and positive")
        if not isinstance(max_pages, int) or isinstance(max_pages, bool) or not 1 <= max_pages <= 10:
            raise ValueError("max_pages must be between 1 and 10")
        if not isinstance(page_size, int) or isinstance(page_size, bool) or not 1 <= page_size <= 100:
            raise ValueError("page_size must be between 1 and 100")
        if not isinstance(max_response_bytes, int) or isinstance(max_response_bytes, bool) or max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be positive")
        if not isinstance(retry_attempts, int) or isinstance(retry_attempts, bool) or not 0 <= retry_attempts <= 3:
            raise ValueError("retry_attempts must be between 0 and 3")
        if not isinstance(retry_max_seconds, (int, float)) or isinstance(retry_max_seconds, bool) or not math.isfinite(retry_max_seconds) or not 0 <= retry_max_seconds <= 30:
            raise ValueError("retry_max_seconds must be between 0 and 30")
        if opener is not None and not callable(opener):
            raise TypeError("opener must be callable")
        if not callable(sleep):
            raise TypeError("sleep must be callable")
        self._authorization = "Basic " + base64.b64encode((api_key.strip() + ":").encode()).decode("ascii")
        self.timeout, self.max_pages, self.page_size = float(timeout), max_pages, page_size
        self.max_response_bytes, self.retry_attempts = max_response_bytes, retry_attempts
        self.retry_max_seconds = float(retry_max_seconds)
        self.opener = opener or build_opener(_RejectRedirects()).open
        self.sleep = sleep

    def _retry_delay(self, error: HTTPError, attempt: int) -> float:
        raw = error.headers.get("Retry-After") if error.headers else None
        delay = None
        if raw:
            try:
                delay = float(raw)
            except ValueError:
                try:
                    delay = max(0.0, (parsedate_to_datetime(raw) - datetime.now(timezone.utc)).total_seconds())
                except (TypeError, ValueError, OverflowError):
                    delay = None
        if delay is None:
            delay = min(self.retry_max_seconds, 0.5 * (2 ** attempt))
        return min(self.retry_max_seconds, max(0.0, delay))

    def _get_json(self, url: str) -> dict:
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "api.company-information.service.gov.uk" or parsed.port not in (None, 443):
            raise ValueError("refusing non-canonical Companies House API URL")
        request = Request(url, headers={
            "Authorization": self._authorization,
            "Accept": "application/json",
            "User-Agent": "V36-global-biotech-scanner/1.0",
        }, method="GET")
        for attempt in range(self.retry_attempts + 1):
            try:
                response = self.opener(request, timeout=self.timeout)
                try:
                    payload = response.read(self.max_response_bytes + 1)
                finally:
                    response.close()
                if len(payload) > self.max_response_bytes:
                    raise ValueError("Companies House response exceeds configured size limit")
                decoded = json.loads(payload.decode("utf-8"))
                if not isinstance(decoded, dict):
                    raise ValueError("Companies House response must be a JSON object")
                return decoded
            except HTTPError as exc:
                if exc.code not in (429, 500, 502, 503, 504) or attempt >= self.retry_attempts:
                    raise
                self.sleep(self._retry_delay(exc, attempt))
            except (URLError, TimeoutError, ConnectionError):
                if attempt >= self.retry_attempts:
                    raise
                self.sleep(min(self.retry_max_seconds, 0.5 * (2 ** attempt)))
        raise RuntimeError("unreachable retry state")

    def search_companies(self, query: str) -> tuple[CompaniesHouseCandidate, ...]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("company search query is required")
        retrieved_at = datetime.now(timezone.utc)
        candidates = {}
        for page in range(self.max_pages):
            start_index = page * self.page_size
            url = API_ROOT + SEARCH_PATH + "?" + urlencode({
                "q": query.strip(), "items_per_page": self.page_size, "start_index": start_index,
            })
            payload = self._get_json(url)
            items = payload.get("items", [])
            if not isinstance(items, list):
                raise ValueError("Companies House items must be a list")
            for item in items:
                if not isinstance(item, dict):
                    continue
                number, title = item.get("company_number"), item.get("title")
                if not isinstance(number, str) or not number.strip() or not isinstance(title, str) or not title.strip():
                    continue
                normalized_number = number.strip()
                # Registrar identifiers are untrusted response data. Reject
                # control characters and unreasonable lengths before they enter
                # stable issuer IDs or provenance-derived profile URLs.
                if len(normalized_number) > 64 or any(ord(char) < 32 or ord(char) == 127 for char in normalized_number):
                    continue
                # Normalize before deduplication: padded representations of the
                # same registrar identity must not become separate candidates.
                normalized_title = title.strip()
                candidates.setdefault(normalized_number, CompaniesHouseCandidate(
                    company_number=normalized_number,
                    title=normalized_title,
                    company_status=item.get("company_status") if isinstance(item.get("company_status"), str) else None,
                    company_type=item.get("company_type") if isinstance(item.get("company_type"), str) else None,
                    # Treat the registrar-supplied identifier as one URL path
                    # segment; never let untrusted response text alter the URL.
                    company_profile_url=API_ROOT + "/company/" + quote(normalized_number, safe=""),
                    source_url=url,
                    retrieved_at=retrieved_at,
                ))
            total = payload.get("total_results")
            # The public API defines total_results as a non-negative integer.
            # Ignore booleans (Python treats bool as int) for compatibility with
            # defensive pagination tests, but reject other malformed values so
            # corrupted metadata cannot silently alter page traversal.
            if total is not None and not isinstance(total, bool):
                if not isinstance(total, int) or total < 0:
                    raise ValueError("Companies House total_results must be a non-negative integer")
            if not items or (isinstance(total, int) and not isinstance(total, bool) and start_index + len(items) >= total):
                break
        return tuple(candidates.values())


class CompaniesHouseIssuerAdapter:
    """Convert official registrar search results to shared issuer records.

    Companies House establishes legal-entity identity only. This adapter never
    infers an exchange, ticker, security, or primary listing from a company name.
    """

    source_name = "UK Companies House Public Data API"
    market = "GB"

    def __init__(self, client: CompaniesHouseClient, query: str):
        if not isinstance(client, CompaniesHouseClient):
            raise TypeError("client must be a CompaniesHouseClient")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("company search query is required")
        self.client = client
        self.query = query.strip()

    def fetch_issuers(self) -> AdapterBatch:
        candidates = self.client.search_companies(self.query)
        retrieved_at = (
            max(candidate.retrieved_at for candidate in candidates)
            if candidates else datetime.now(timezone.utc)
        )
        source_url = API_ROOT + SEARCH_PATH + "?" + urlencode({
            "q": self.query,
            "items_per_page": self.client.page_size,
            "start_index": 0,
        })
        issuers = tuple(
            Issuer(
                issuer_id="GB:COMPANIES_HOUSE:" + candidate.company_number,
                legal_name=candidate.title,
                domicile="GB",
            )
            for candidate in candidates
        )
        return AdapterBatch(
            source_name=self.source_name,
            market=self.market,
            retrieved_at=retrieved_at,
            source_url=source_url,
            issuers=issuers,
            warnings=(
                "Companies House confirms registrar company identity only; exchange listing and primary-listing status require separate official verification.",
            ),
            discovered_records=len(candidates),
        )
