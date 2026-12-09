"""Safe extraction of selected XBRL members from official EDINET ZIP payloads."""
from __future__ import annotations
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile,BadZipFile

def extract_edinet_xbrl_members(archive_bytes: bytes,max_expanded_bytes: int=100_000_000,
                                max_member_bytes: int=25_000_000) -> dict[str,bytes]:
    if not isinstance(archive_bytes,(bytes,bytearray)) or not archive_bytes:
        raise ValueError("EDINET archive bytes are required")
    if not isinstance(max_expanded_bytes,int) or max_expanded_bytes<=0:
        raise ValueError("max_expanded_bytes must be positive")
    if not isinstance(max_member_bytes,int) or max_member_bytes<=0:
        raise ValueError("max_member_bytes must be positive")
    try:
        with ZipFile(BytesIO(archive_bytes)) as archive:
            members=archive.infolist()
            if sum(item.file_size for item in members)>max_expanded_bytes:
                raise ValueError("EDINET archive expanded size exceeds configured limit")
            selected={}
            for item in members:
                path=PurePosixPath(item.filename)
                if path.is_absolute() or ".." in path.parts or "\\" in item.filename:
                    raise ValueError("EDINET archive contains an unsafe member path")
                if item.is_dir():
                    continue
                if item.file_size>max_member_bytes:
                    raise ValueError("EDINET archive member exceeds configured size limit")
                if path.suffix.lower() not in {".xbrl",".xml"}:
                    continue
                content=archive.read(item)
                if len(content)!=item.file_size:
                    raise ValueError("EDINET archive member size mismatch")
                selected[item.filename]=content
            if archive.testzip() is not None:
                raise ValueError("EDINET archive failed CRC validation")
            if not selected:
                raise ValueError("EDINET archive contains no XBRL/XML members")
            return selected
    except BadZipFile as exc:
        raise ValueError("EDINET response is not a valid ZIP archive") from exc
