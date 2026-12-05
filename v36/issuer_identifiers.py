"""Typed cross-market issuer identifiers with provenance and conflict controls."""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date
import re

_ALLOWED={"LEI","SEC_CIK","EDINET","JCN","DART_CORP","ISIN","SEDOL","RIC","FIGI"}

@dataclass(frozen=True)
class IssuerIdentifier:
    issuer_id: str
    namespace: str
    value: str
    source_url: str
    verified: bool
    valid_from: str | None = None
    valid_to: str | None = None

    def __post_init__(self):
        if not isinstance(self.issuer_id, str) or not self.issuer_id.strip():
            raise ValueError("issuer ID is required")
        if not isinstance(self.namespace, str) or self.namespace not in _ALLOWED:
            raise ValueError("supported identifier namespace is required")
        if not isinstance(self.value, str) or not self.value.strip() or self.value != self.value.strip():
            raise ValueError("identifier value must be non-empty and trimmed")
        if (not isinstance(self.source_url, str)
                or not self.source_url.startswith("https://")):
            raise ValueError("identifier source URL must be HTTPS")
        if not isinstance(self.verified,bool):
            raise ValueError("identifier verified flag must be a boolean")
        if self.namespace=="LEI" and not re.fullmatch(r"[A-Z0-9]{20}",self.value):
            raise ValueError("LEI must contain 20 uppercase alphanumeric characters")
        if self.namespace=="SEC_CIK":
            if not re.fullmatch(r"\d{1,10}",self.value):
                raise ValueError("SEC CIK must contain up to 10 digits")
            object.__setattr__(self,"value",self.value.zfill(10))
        if self.namespace=="ISIN" and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}",self.value):
            raise ValueError("ISIN must contain two country letters and ten alphanumeric characters")
        if self.namespace=="EDINET" and not re.fullmatch(r"E\d{5}",self.value):
            raise ValueError("EDINET code must be E followed by five digits")
        if self.namespace=="JCN" and not re.fullmatch(r"\d{13}",self.value):
            raise ValueError("Japanese corporate number must contain 13 digits")
        if self.namespace=="DART_CORP" and not re.fullmatch(r"\d{8}",self.value):
            raise ValueError("DART corporation code must contain eight digits")
        for value in (self.valid_from,self.valid_to):
            if value is not None:
                if not isinstance(value,str):
                    raise ValueError("identifier validity dates must be ISO date strings")
                try:
                    parsed = date.fromisoformat(value)
                except ValueError as exc:
                    raise ValueError("identifier validity dates must be ISO dates") from exc
                if parsed.isoformat() != value:
                    raise ValueError("identifier validity dates must be canonical YYYY-MM-DD strings")
        if self.valid_from and self.valid_to and date.fromisoformat(self.valid_to)<date.fromisoformat(self.valid_from):
            raise ValueError("identifier valid_to cannot precede valid_from")
        if self.namespace=="SEDOL" and not re.fullmatch(r"[A-Z0-9]{7}",self.value):
            raise ValueError("SEDOL must contain seven uppercase alphanumeric characters")
        if self.namespace=="FIGI" and not re.fullmatch(r"BBG[A-Z0-9]{9}",self.value):
            raise ValueError("FIGI must contain 12 characters beginning with BBG")

    @property
    def key(self):
        return (self.namespace,self.value)

@dataclass
class IssuerIdentifierRegistry:
    _owners: dict[tuple[str,str],str]=field(default_factory=dict)
    _records: dict[tuple[str,str],IssuerIdentifier]=field(default_factory=dict)

    def register(self,identifier: IssuerIdentifier):
        self.register_many((identifier,))

    def register_many(self,identifiers):
        """Atomically register a batch; one conflict leaves the registry unchanged."""
        if not isinstance(identifiers, (tuple, list)):
            raise TypeError("issuer identifiers must be a tuple or list")
        if any(not isinstance(item, IssuerIdentifier) for item in identifiers):
            raise TypeError("every identifier must be an IssuerIdentifier")
        staged_owners=dict(self._owners)
        staged_records=dict(self._records)
        for identifier in identifiers:
            owner=staged_owners.get(identifier.key)
            if owner is not None and owner!=identifier.issuer_id:
                raise ValueError(f"identifier already assigned to issuer {owner}")
            previous=staged_records.get(identifier.key)
            if previous and previous.issuer_id==identifier.issuer_id:
                # A lower-confidence duplicate must never downgrade an existing
                # verified identifier. A later verified source may upgrade an
                # earlier unverified record without changing ownership.
                if previous.verified and not identifier.verified:
                    continue
            staged_owners[identifier.key]=identifier.issuer_id
            staged_records[identifier.key]=identifier
        self._owners=staged_owners
        self._records=staged_records

    def owner(self,namespace: str,value: str) -> str | None:
        return self._owners.get((namespace,value))

    def identifiers_for(self,issuer_id: str) -> tuple[IssuerIdentifier,...]:
        return tuple(sorted((record for record in self._records.values() if record.issuer_id==issuer_id),
                            key=lambda item:(item.namespace,item.value)))

    def __len__(self):
        return len(self._records)
