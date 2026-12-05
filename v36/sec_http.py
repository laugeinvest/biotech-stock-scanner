"""Shared conservative SEC HTTP transport with process-wide rate pacing and retries."""
from __future__ import annotations
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
import json
import os
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_LOCK = threading.Lock()
_LAST_REQUEST = 0.0


def sec_user_agent(value: str | None = None) -> str:
    agent=(value or os.getenv("SEC_USER_AGENT","")).strip()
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
    if min_interval < 0.1:
        raise ValueError("SEC request interval must be at least 0.1 seconds")
    if not isinstance(retries, int) or retries < 0:
        raise ValueError("retries must be a non-negative integer")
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
                    raw=response.read()
                _LAST_REQUEST=time.monotonic()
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
