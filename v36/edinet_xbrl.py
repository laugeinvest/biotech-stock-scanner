"""Parse selected XBRL members from an EDINET filing without guessing issuer metrics."""
from __future__ import annotations
from datetime import datetime
from .xbrl_parser import ParsedXbrlDocument,parse_xbrl_document

def parse_edinet_xbrl_members(members: dict[str,bytes],document_id: str,
                              retrieved_at: datetime | None=None) -> tuple[ParsedXbrlDocument,...]:
    if not document_id or not document_id.replace("_","").replace("-","").isalnum():
        raise ValueError("Invalid EDINET document ID")
    if not isinstance(members,dict) or not members:
        raise ValueError("EDINET XBRL members are required")
    parsed=[]
    for path,payload in sorted(members.items()):
        lower=path.lower()
        if not lower.endswith((".xbrl",".xml")):
            continue
        if not isinstance(payload,bytes):
            raise ValueError("EDINET XBRL member payloads must be bytes")
        url=f"https://api.edinet-fsa.go.jp/api/v2/documents/{document_id}#{path}"
        parsed.append(parse_xbrl_document(payload,url,retrieved_at))
    if not parsed:
        raise ValueError("No XBRL/XML members were available for parsing")
    return tuple(parsed)
