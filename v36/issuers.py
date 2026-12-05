"""Canonical issuer and listing registry primitives for a multi-market universe."""
from __future__ import annotations
from dataclasses import dataclass, field
import re


@dataclass(frozen=True)
class Listing:
    ticker: str
    exchange: str
    country: str
    currency: str
    security_type: str = "COMMON"
    isin: str | None = None
    is_primary: bool = False

    def __post_init__(self):
        if not self.ticker.strip() or self.ticker != self.ticker.strip():
            raise ValueError("ticker must be non-empty and trimmed")
        if not self.exchange.strip() or not self.security_type.strip():
            raise ValueError("exchange and security type are required")
        if not re.fullmatch(r"[A-Z]{2}", self.country):
            raise ValueError("country must be an ISO-style two-letter uppercase code")
        if not re.fullmatch(r"[A-Z]{3}", self.currency):
            raise ValueError("currency must be a three-letter uppercase code")
        if self.isin is not None and not re.fullmatch(r"[A-Z0-9]{12}", self.isin):
            raise ValueError("ISIN must contain 12 uppercase alphanumeric characters")

    @property
    def listing_key(self) -> str:
        return f"{self.exchange.upper()}:{self.ticker.upper()}:{self.security_type.upper()}"


@dataclass(frozen=True)
class Issuer:
    issuer_id: str
    legal_name: str
    domicile: str
    lei: str | None = None
    listings: tuple[Listing, ...] = ()

    def __post_init__(self):
        if not self.issuer_id.strip() or not self.legal_name.strip():
            raise ValueError("stable issuer ID and legal name are required")
        if not re.fullmatch(r"[A-Z]{2}", self.domicile):
            raise ValueError("domicile must be a two-letter uppercase country code")
        if self.lei is not None and not re.fullmatch(r"[A-Z0-9]{20}", self.lei):
            raise ValueError("LEI must contain 20 uppercase alphanumeric characters")
        primary_count = sum(1 for listing in self.listings if listing.is_primary)
        if len(self.listings) and primary_count != 1:
            raise ValueError("an issuer with listings must have exactly one primary listing")


@dataclass
class IssuerRegistry:
    _issuers: dict[str, Issuer] = field(default_factory=dict)
    _listing_owners: dict[str, str] = field(default_factory=dict)

    def register(self, issuer: Issuer) -> None:
        if issuer.issuer_id in self._issuers:
            raise ValueError(f"duplicate issuer_id: {issuer.issuer_id}")
        keys = [listing.listing_key for listing in issuer.listings]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate listing inside issuer")
        conflicts = [key for key in keys if key in self._listing_owners]
        if conflicts:
            raise ValueError(f"listing already assigned: {conflicts[0]}")
        self._issuers[issuer.issuer_id] = issuer
        for key in keys:
            self._listing_owners[key] = issuer.issuer_id

    def get(self, issuer_id: str) -> Issuer | None:
        return self._issuers.get(issuer_id)

    def owner_of(self, listing: Listing) -> str | None:
        return self._listing_owners.get(listing.listing_key)

    def __len__(self) -> int:
        return len(self._issuers)
