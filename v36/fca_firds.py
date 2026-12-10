"""Bounded read-only client for the FCA FIRDS file index (not an issuer/listing registry)."""
from __future__ import annotations

from dataclasses import dataclass
import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

FIRDS_INDEX = "https://api.data.fca.org.uk/fca_data_firds_files"
ALLOWED_TYPES = frozenset({"FULINS", "DLTINS", "FULCAN"})


class _RejectRedirects(HTTPRedirectHandler):
    """FIRDS endpoints are fixed; never follow a redirect to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class FirdsFile:
    file_type: str
    file_name: str
    download_link: str
    publication_date: str
    last_refreshed: str | None


class FcaFirdsIndexClient:
    """Fetch metadata only; downloaded ZIP/XML parsing is deliberately separate."""

    def __init__(self, opener=None, timeout: float = 20.0, max_bytes: int = 2_000_000,
                 page_size: int = 100, max_pages: int = 3, retries: int = 2,
                 sleep=time.sleep):
        if timeout <= 0 or max_bytes < 1 or not 1 <= page_size <= 100:
            raise ValueError("invalid FIRDS transport bounds")
        if not 1 <= max_pages <= 20 or not 0 <= retries <= 5:
            raise ValueError("invalid FIRDS pagination/retry bounds")
        self.opener = opener or build_opener(_RejectRedirects()).open
        self.timeout, self.max_bytes = timeout, max_bytes
        self.page_size, self.max_pages, self.retries = page_size, max_pages, retries
        self.sleep = sleep

    @staticmethod
    def _validate_url(url: str) -> None:
        parsed = urlparse(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "api.data.fca.org.uk"
            or parsed.port not in (None, 443)
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("FIRDS index requests must use the official FCA API host; canonical official FCA API authority required")

    def _get_page(self, url: str) -> dict:
        self._validate_url(url)
        last = None
        for attempt in range(self.retries + 1):
            request = Request(url, headers={"Accept": "application/json",
                                            "User-Agent": "V36 Global Biotech Scanner"})
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    raw = response.read(self.max_bytes + 1)
                if len(raw) > self.max_bytes:
                    raise ValueError("FIRDS index response exceeds configured byte limit")
                payload = json.loads(raw.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("FIRDS index response must be a JSON object")
                return payload
            except HTTPError as exc:
                last = exc
                if exc.code not in (429, 500, 502, 503, 504) or attempt == self.retries:
                    raise
                delay = min(30, 2 ** attempt)
                self.sleep(delay)
            except (URLError, TimeoutError, OSError) as exc:
                last = exc
                if attempt == self.retries:
                    raise
                self.sleep(min(30, 2 ** attempt))
        raise last

    @staticmethod
    def _validate_download_url(url: str) -> None:
        parsed = urlparse(url)
        decoded_path = unquote(parsed.path)
        segments = decoded_path.split("/")
        if (
            parsed.scheme != "https"
            or parsed.hostname != "data.fca.org.uk"
            or parsed.port not in (None, 443)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or not parsed.path.startswith("/artefacts/FIRDS/")
            or not decoded_path.startswith("/artefacts/FIRDS/")
            or "\\" in parsed.path
            or "\\" in decoded_path
            or any(segment in {".", ".."} for segment in segments)
            or any(ord(char) < 32 or ord(char) == 127 for char in decoded_path)
        ):
            raise ValueError(
                "FIRDS download link must use the official FCA data host; canonical official FCA data authority and canonical HTTPS FCA artefact authority /artefacts/FIRDS/ path required"
            )

    def list_files(self, query: str, from_offset: int = 0) -> tuple[FirdsFile, ...]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("FIRDS query is required")
        if not isinstance(from_offset, int) or isinstance(from_offset, bool) or from_offset < 0:
            raise ValueError("from_offset must be a non-negative integer")
        files = []
        offset = from_offset
        for _ in range(self.max_pages):
            params = urlencode({"q": query, "from": offset, "size": self.page_size, "pretty": "false"})
            payload = self._get_page(FIRDS_INDEX + "?" + params)
            hits = payload.get("hits")
            rows = hits.get("hits") if isinstance(hits, dict) else None
            if not isinstance(rows, list):
                raise ValueError("FIRDS index response is missing hits.hits")
            for row in rows:
                source = row.get("_source") if isinstance(row, dict) else None
                if not isinstance(source, dict):
                    raise ValueError("FIRDS index hit is missing _source")
                kind, name, link = source.get("file_type"), source.get("file_name"), source.get("download_link")
                if kind not in ALLOWED_TYPES or not all(isinstance(v, str) and v for v in (name, link)):
                    raise ValueError("FIRDS file metadata is invalid")
                self._validate_download_url(link)
                pub = source.get("publication_date")
                if not isinstance(pub, str) or not pub:
                    raise ValueError("FIRDS publication_date is missing")
                refreshed = source.get("last_refreshed")
                files.append(FirdsFile(kind, name, link, pub, refreshed if isinstance(refreshed, str) else None))
            if len(rows) < self.page_size:
                break
            offset += len(rows)
        return tuple(files)
