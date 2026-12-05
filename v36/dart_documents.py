"""Safe extraction and parsing of XBRL members from official DART filing ZIPs."""
from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import PurePosixPath
from urllib.parse import quote
from zipfile import BadZipFile, ZipFile

from .xbrl_parser import ParsedXbrlDocument, parse_xbrl_document


def extract_dart_xbrl_members(
    archive_bytes: bytes,
    max_expanded_bytes: int = 100_000_000,
    max_member_bytes: int = 25_000_000,
) -> dict[str, bytes]:
    """Extract only XML/XBRL files after validating every ZIP member."""
    if not isinstance(archive_bytes, (bytes, bytearray)) or not archive_bytes:
        raise ValueError("DART archive bytes are required")
    for name, value in (
        ("max_expanded_bytes", max_expanded_bytes),
        ("max_member_bytes", max_member_bytes),
    ):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
    try:
        with ZipFile(BytesIO(archive_bytes)) as archive:
            members = archive.infolist()
            if sum(item.file_size for item in members) > max_expanded_bytes:
                raise ValueError("DART archive expanded size exceeds configured limit")
            selected = {}
            for item in members:
                path = PurePosixPath(item.filename)
                if (
                    path.is_absolute()
                    or not path.parts
                    or ".." in path.parts
                    or "\\\\" in item.filename
                    or any(ord(char) < 0x20 for char in item.filename)
                ):
                    raise ValueError("DART archive contains an unsafe member path")
                if item.is_dir():
                    continue
                # Reject symbolic links and special filesystem entries.
                unix_mode = (item.external_attr >> 16) & 0xFFFF
                file_type = unix_mode & 0o170000
                if file_type not in (0, 0o100000):
                    raise ValueError("DART archive contains a non-regular file member")
                if item.file_size > max_member_bytes:
                    raise ValueError("DART archive member exceeds configured size limit")
                if path.suffix.lower() not in {".xbrl", ".xml"}:
                    continue
                if item.filename in selected:
                    raise ValueError("DART archive contains duplicate XBRL member paths")
                content = archive.read(item)
                if len(content) != item.file_size:
                    raise ValueError("DART archive member size mismatch")
                selected[item.filename] = content
            if archive.testzip() is not None:
                raise ValueError("DART archive failed CRC validation")
            if not selected:
                raise ValueError("DART archive contains no XBRL/XML members")
            return selected
    except BadZipFile as exc:
        raise ValueError("DART response is not a valid ZIP archive") from exc


def parse_dart_xbrl_members(
    members: dict[str, bytes],
    receipt_number: str,
    retrieved_at: datetime | None = None,
) -> tuple[ParsedXbrlDocument, ...]:
    """Parse selected DART filing members and preserve receipt-level provenance."""
    import re

    if not isinstance(receipt_number, str) or not re.fullmatch(r"\\d{14}", receipt_number):
        raise ValueError("DART receipt number must contain 14 digits")
    if not isinstance(members, dict) or not members:
        raise ValueError("DART XBRL members are required")
    parsed = []
    for path, payload in sorted(members.items()):
        if not isinstance(path, str) or not path.lower().endswith((".xbrl", ".xml")):
            continue
        if not isinstance(payload, bytes):
            raise ValueError("DART XBRL member payloads must be bytes")
        source_url = (
            "https://opendart.fss.or.kr/api/document.xml"
            f"?rcept_no={receipt_number}#{quote(path, safe='/')}"
        )
        parsed.append(parse_xbrl_document(payload, source_url, retrieved_at))
    if not parsed:
        raise ValueError("No XBRL/XML members were available for parsing")
    return tuple(parsed)
