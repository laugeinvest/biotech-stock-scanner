"""Defensive parser primitives for the official Companies House newline-delimited stream.

This module deliberately does not open a long-lived connection or persist checkpoints.
A caller must persist a timepoint only after its corresponding event is durably applied.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Iterable, Iterator
from urllib.parse import unquote, urlsplit

STREAM_URL = "https://stream.companieshouse.gov.uk/companies"


@dataclass(frozen=True)
class CompaniesHouseStreamEvent:
    timepoint: int
    event_type: str
    resource_id: str
    resource_kind: str
    resource_uri: str
    published_at: str
    data: dict | None


def parse_stream_line(line: bytes | str, *, max_line_bytes: int = 1_000_000) -> CompaniesHouseStreamEvent | None:
    """Parse one stream record; blank heartbeat lines return None.

    Size is checked before decoding/JSON parsing. Deleted events may omit data;
    changed events must contain an object. Timepoints are opaque non-negative
    integers and booleans are rejected (despite bool being an int subclass).
    """
    if not isinstance(max_line_bytes, int) or isinstance(max_line_bytes, bool) or max_line_bytes < 1:
        raise ValueError("max_line_bytes must be a positive integer")
    if isinstance(line, str):
        try:
            raw = line.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError("stream line is not valid UTF-8") from exc
    elif isinstance(line, bytes):
        raw = line
    else:
        raise TypeError("stream line must be bytes or str")
    # Bound the original record before normalization: stripping CR/LF first
    # would let arbitrarily large heartbeat/terminator padding bypass the cap.
    if len(raw) > max_line_bytes:
        raise ValueError("Companies House stream line exceeds configured size limit")
    raw = raw.rstrip(b"\r\n")
    if not raw:
        return None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Companies House stream line is not valid UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("Companies House stream event must be a JSON object")
    event = payload.get("event")
    if not isinstance(event, dict):
        raise ValueError("Companies House stream event metadata is missing")
    timepoint = event.get("timepoint")
    if not isinstance(timepoint, int) or isinstance(timepoint, bool) or timepoint < 0:
        raise ValueError("Companies House stream timepoint must be a non-negative integer")
    event_type = event.get("type")
    if event_type not in {"changed", "deleted"}:
        raise ValueError("Companies House stream event type must be changed or deleted")
    resource_id = payload.get("resource_id")
    resource_kind = payload.get("resource_kind")
    resource_uri = payload.get("resource_uri")
    published_at = event.get("published_at")
    for field, value in (("resource_id", resource_id), ("resource_kind", resource_kind),
                         ("resource_uri", resource_uri), ("published_at", published_at)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Companies House stream {field} is required")
    # Stream resource URIs must remain origin-relative API paths. Reject URL
    # authority/query/fragment components and traversal after percent-decoding;
    # proxies and URL libraries may normalize encoded dot segments differently.
    parsed_uri = urlsplit(resource_uri)
    decoded_path = unquote(parsed_uri.path)
    path_segments = decoded_path.split("/")
    if (not resource_uri.startswith("/") or resource_uri.startswith("//")
            or parsed_uri.scheme or parsed_uri.netloc or parsed_uri.query or parsed_uri.fragment
            or "\\" in resource_uri or "\\" in decoded_path
            or any(segment in {".", ".."} for segment in path_segments)
            or any(ord(char) < 32 or ord(char) == 127 for char in decoded_path)
            or any(ord(char) < 32 or ord(char) == 127 for char in resource_uri)):
        raise ValueError("Companies House stream resource_uri must be a safe relative API path")
    data = payload.get("data")
    if event_type == "changed" and not isinstance(data, dict):
        raise ValueError("changed Companies House stream event requires object data")
    if event_type == "deleted" and data is not None and not isinstance(data, dict):
        raise ValueError("deleted Companies House stream data must be an object when present")
    return CompaniesHouseStreamEvent(
        timepoint=timepoint, event_type=event_type, resource_id=resource_id,
        resource_kind=resource_kind, resource_uri=resource_uri,
        published_at=published_at, data=data,
    )


def iter_stream_events(lines: Iterable[bytes | str], *, max_line_bytes: int = 1_000_000) -> Iterator[CompaniesHouseStreamEvent]:
    """Yield validated events, ignoring blank heartbeat lines.

    The iterator does not advance or store a checkpoint; callers should persist
    event.timepoint only after successfully applying that event.
    """
    for line in lines:
        event = parse_stream_line(line, max_line_bytes=max_line_bytes)
        if event is not None:
            yield event
