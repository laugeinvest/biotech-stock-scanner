"""Shared conservative SEC HTTP transport with process-wide rate pacing and retries."""
from __future__ import annotations
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
import json
import os
import threading
import time
import math
from urllib.parse import urlparse
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_LOCK = threading.Lock()
_LAST_REQUEST = 0.0
MAX_RESPONSE_BYTES = 10 * 1024 * 1024


def sec_user_agent(value: str | None = None) -> str:
    candidate = value if value is not None else os.getenv("SEC_USER_AGENT", "")
    if not isinstance(candidate, str):
        raise ValueError("SEC_USER_AGENT must be a string")
    agent=candidate.strip()
    if not agent or "@" not in agent or "\n" in agent or "\r" in agent:
        raise ValueError("Set SEC_USER_AGENT to an identifying name and monitored contact email")
    return agent


def _retry_delay(error, attempt: int) -> float:
    header = error.headers.get("Retry-After") if getattr(error,"headers",None) else None
    if header:
        try:
            return min(600.0, max(1.0, float(header)))
        except ValueError:
            try:
                dt=parsedate_to_datetime(header)
                return min(600.0,max(1.0,(dt-datetime.now(timezone.utc)).total_seconds()))
            except Exception:
                pass
    return min(60.0, float(2 ** attempt))


def sec_get_json(url: str, user_agent: str, opener=None, min_interval: float=0.125, retries: int=3):
    global _LAST_REQUEST
    parsed_url = urlparse(url) if isinstance(url, str) else None
    if parsed_url is None or parsed_url.scheme != "https" or not (
        parsed_url.hostname == "sec.gov"
        or (parsed_url.hostname or "").endswith(".sec.gov")
    ):
        raise ValueError("SEC transport accepts HTTPS URLs on official sec.gov hosts only")
    sec_user_agent(user_agent)
    if (not isinstance(min_interval, (int, float)) or isinstance(min_interval, bool)
            or not math.isfinite(min_interval) or min_interval < 0.1):
        raise ValueError("SEC request interval must be finite and at least 0.1 seconds")
    if not isinstance(retries, int) or isinstance(retries, bool) or retries < 0:
        raise ValueError("retries must be a non-negative integer")
    if opener is not None and not callable(opener):
        raise TypeError("SEC opener must be callable")
    open_url=opener or urlopen
    last_error=None
    for attempt in range(retries+1):
        with _LOCK:
            wait=min_interval-(time.monotonic()-_LAST_REQUEST)
            if wait>0:
                time.sleep(wait)
            request=Request(url,headers={
                "User-Agent":user_agent,
                "Accept":"application/json",
                # Avoid requesting compressed data because urllib does not transparently
                # decompress every response implementation.
            })
            try:
                with open_url(request,timeout=30) as response:
                    raw=response.read(MAX_RESPONSE_BYTES + 1)
                _LAST_REQUEST=time.monotonic()
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise ValueError(f"SEC response exceeds {MAX_RESPONSE_BYTES} byte limit")
                return json.loads(raw.decode("utf-8"))
            except HTTPError as exc:
                _LAST_REQUEST=time.monotonic()
                last_error=exc
                if exc.code not in (429,500,502,503,504) or attempt>=retries:
                    raise
                delay=_retry_delay(exc,attempt)
            except (URLError, TimeoutError, OSError) as exc:
                _LAST_REQUEST=time.monotonic()
                last_error=exc
                if attempt>=retries:
                    raise
                delay=min(60.0,float(2**attempt))
        time.sleep(delay)
    raise last_error


def sec_get_document(
    url: str,
    user_agent: str,
    opener=None,
    min_interval: float = 0.125,
    retries: int = 3,
) -> bytes:
    """Fetch a bounded SEC filing document using the shared SEC pacing policy.

    Only HTTPS SEC hosts are accepted. The response is returned as bytes so callers
    can parse HTML or XBRL without lossy implicit decoding. Transport errors and
    retry behavior match sec_get_json; response bodies are capped at 10 MiB.
    """
    global _LAST_REQUEST
    parsed_url = urlparse(url) if isinstance(url, str) else None
    if parsed_url is None or parsed_url.scheme != "https" or not (
        parsed_url.hostname == "sec.gov"
        or (parsed_url.hostname or "").endswith(".sec.gov")
    ):
        raise ValueError("SEC transport accepts HTTPS URLs on official sec.gov hosts only")
    sec_user_agent(user_agent)
    if (
        not isinstance(min_interval, (int, float))
        or isinstance(min_interval, bool)
        or not math.isfinite(min_interval)
        or min_interval < 0.1
    ):
        raise ValueError("SEC request interval must be finite and at least 0.1 seconds")
    if not isinstance(retries, int) or isinstance(retries, bool) or retries < 0:
        raise ValueError("retries must be a non-negative integer")
    if opener is not None and not callable(opener):
        raise TypeError("SEC opener must be callable")
    open_url = opener or urlopen
    last_error = None
    for attempt in range(retries + 1):
        with _LOCK:
            wait = min_interval - (time.monotonic() - _LAST_REQUEST)
            if wait > 0:
                time.sleep(wait)
            request = Request(url, headers={
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            })
            try:
                with open_url(request, timeout=30) as response:
                    raw = response.read(MAX_RESPONSE_BYTES + 1)
                _LAST_REQUEST = time.monotonic()
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise ValueError(f"SEC response exceeds {MAX_RESPONSE_BYTES} byte limit")
                return raw
            except HTTPError as exc:
                _LAST_REQUEST = time.monotonic()
                last_error = exc
                if exc.code not in (429, 500, 502, 503, 504) or attempt >= retries:
                    raise
                delay = _retry_delay(exc, attempt)
            except (URLError, TimeoutError, OSError) as exc:
                _LAST_REQUEST = time.monotonic()
                last_error = exc
                if attempt >= retries:
                    raise
                delay = min(60.0, float(2 ** attempt))
        time.sleep(delay)
    raise last_error
