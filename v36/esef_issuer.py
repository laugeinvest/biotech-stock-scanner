"""ESEF issuer identity candidates keyed by validated Legal Entity Identifiers."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime,timezone
import re
from .adapters import AdapterBatch
from .issuers import Issuer

ESEF_SOURCE_URL="https://www.esma.europa.eu/issuer-disclosure"

def is_valid_lei(value: str) -> bool:
    """Validate LEI shape and ISO 17442 MOD 97 checksum."""
    if not isinstance(value,str) or not re.fullmatch(r"[A-Z0-9]{20}",value):
        return False
    expanded="".join(str(int(char)) if char.isdigit() else str(ord(char)-55) for char in value)
    remainder=0
    for char in expanded:
        remainder=(remainder*10+int(char))%97
    return remainder==1

@dataclass(frozen=True)
class EsefIssuerLead:
    lei: str
    legal_name: str
    report_url: str
    country: str | None = None

    def __post_init__(self):
        if not is_valid_lei(self.lei):
            raise ValueError("ESEF issuer lead requires a valid LEI")
        if not self.legal_name.strip():
            raise ValueError("ESEF legal name is required")
        if not isinstance(self.report_url,str) or not self.report_url.startswith("https://"):
            raise ValueError("ESEF report URL must be HTTPS")
        if self.country is not None and not re.fullmatch(r"[A-Z]{2}",self.country):
            raise ValueError("country must be a two-letter uppercase code")

def build_esef_issuer_batch(leads: tuple[EsefIssuerLead,...],
                            retrieved_at: datetime | None=None) -> AdapterBatch:
    retrieved_at=retrieved_at or datetime.now(timezone.utc)
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware")
    grouped={}
    conflicted=set()
    warnings=[]
    for lead in leads:
        if lead.lei in conflicted:
            continue
        previous=grouped.get(lead.lei)
        if previous is not None and (previous.legal_name!=lead.legal_name or previous.country!=lead.country):
            warnings.append(f"Conflicting ESEF issuer metadata for LEI {lead.lei}; identity quarantined")
            grouped.pop(lead.lei,None)
            conflicted.add(lead.lei)
            continue
        grouped.setdefault(lead.lei,lead)
    issuers=[]
    for lei,lead in sorted(grouped.items()):
        domicile=lead.country or "ZZ"
        issuers.append(Issuer(issuer_id=f"lei:{lei}",legal_name=lead.legal_name,
            domicile=domicile,lei=lei))
    warnings.extend([
        "ESEF reports are issuer disclosures and do not by themselves prove exchange listing",
        "LEI identifies a legal entity; group-parent and listed-security relationships require separate verification",
        "Only report records with validated LEI values are admitted to this identity batch"
    ])
    return AdapterBatch("European ESEF issuer metadata","EU",retrieved_at,
        ESEF_SOURCE_URL,tuple(issuers),tuple(warnings))
