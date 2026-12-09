"""Canonical issuer/listing registry primitives; ambiguous identity is never auto-merged."""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date
import re
import unicodedata


def normalize_name(value: str) -> str:
    """Conservative search normalization; preserves the original display name."""
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^A-Za-z0-9]+", " ", value).strip().lower()
    return re.sub(r"\s+", " ", value)


@dataclass(frozen=True)
class Listing:
    ticker: str
    exchange: str
    country: str
    currency: str
    security_type: str = "COMMON"
    isin: str | None = None
    is_primary: bool = False
    underlying_listing_key: str | None = None
    depositary_ratio: tuple[int, int] | None = None

    def __post_init__(self):
        if not isinstance(self.ticker, str) or not self.ticker.strip() or self.ticker != self.ticker.strip():
            raise ValueError("ticker must be non-empty and trimmed")
        if not isinstance(self.exchange, str) or not self.exchange.strip():
            raise ValueError("exchange is required")
        if not isinstance(self.security_type, str) or not self.security_type.strip():
            raise ValueError("security type is required")
        if not isinstance(self.country, str) or not re.fullmatch(r"[A-Z]{2}", self.country):
            raise ValueError("country must be an ISO-style two-letter uppercase code")
        if not isinstance(self.currency, str) or not re.fullmatch(r"[A-Z]{3}", self.currency):
            raise ValueError("currency must be a three-letter uppercase code")
        if self.isin is not None and (not isinstance(self.isin, str) or not re.fullmatch(r"[A-Z0-9]{12}", self.isin)):
            raise ValueError("ISIN must contain 12 uppercase alphanumeric characters")
        if not isinstance(self.is_primary, bool):
            raise ValueError("is_primary must be a boolean")
        if self.underlying_listing_key is not None and (not isinstance(self.underlying_listing_key, str) or not self.underlying_listing_key.strip()):
            raise ValueError("underlying listing key must be a non-empty string")
        if self.underlying_listing_key and not self.depositary_ratio:
            raise ValueError("depositary receipt must state its underlying ratio")
        if self.depositary_ratio and (not isinstance(self.depositary_ratio, tuple) or len(self.depositary_ratio) != 2 or any(not isinstance(x,int) or isinstance(x,bool) or x <= 0 for x in self.depositary_ratio)):
            raise ValueError("depositary ratio must contain two positive integers")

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
    aliases: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.issuer_id, str) or not self.issuer_id.strip():
            raise ValueError("stable issuer ID is required")
        if not isinstance(self.legal_name, str) or not self.legal_name.strip():
            raise ValueError("legal issuer name is required")
        if not isinstance(self.domicile, str) or not re.fullmatch(r"[A-Z]{2}", self.domicile):
            raise ValueError("domicile must be a two-letter uppercase country code")
        if self.lei is not None and (not isinstance(self.lei, str) or not re.fullmatch(r"[A-Z0-9]{20}", self.lei)):
            raise ValueError("LEI must contain 20 uppercase alphanumeric characters")
        if not isinstance(self.listings, tuple) or any(not isinstance(item, Listing) for item in self.listings):
            raise TypeError("issuer listings must be a tuple of Listing records")
        if not isinstance(self.aliases, tuple) or any(not isinstance(alias, str) or not alias.strip() for alias in self.aliases):
            raise ValueError("issuer aliases cannot be blank")
        primary_count = sum(1 for listing in self.listings if listing.is_primary)
        if len(self.listings) and primary_count != 1:
            raise ValueError("an issuer with listings must have exactly one primary listing")


@dataclass(frozen=True)
class CorporateAction:
    action_id: str
    action_type: str
    effective_date: str
    predecessor_issuer_id: str
    successor_issuer_id: str
    source_url: str
    verified: bool = False

    def __post_init__(self):
        for name, value in (
            ("action_id", self.action_id), ("action_type", self.action_type),
            ("predecessor_issuer_id", self.predecessor_issuer_id),
            ("successor_issuer_id", self.successor_issuer_id),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"corporate action {name} is required")
        if not isinstance(self.effective_date, str):
            raise ValueError("effective_date must be an ISO YYYY-MM-DD date")
        try:
            parsed_date = date.fromisoformat(self.effective_date)
        except ValueError as exc:
            raise ValueError("effective_date must be an ISO YYYY-MM-DD date") from exc
        if parsed_date.isoformat() != self.effective_date:
            raise ValueError("effective_date must be canonical YYYY-MM-DD")
        if not isinstance(self.source_url, str) or not self.source_url.startswith("https://"):
            raise ValueError("corporate action source URL must be HTTPS")
        if not isinstance(self.verified, bool):
            raise ValueError("corporate action verified flag must be a boolean")
        if self.predecessor_issuer_id == self.successor_issuer_id:
            raise ValueError("predecessor and successor must differ")


@dataclass
class IssuerRegistry:
    _issuers: dict[str, Issuer] = field(default_factory=dict)
    _listing_owners: dict[str, str] = field(default_factory=dict)
    _lei_owners: dict[str, str] = field(default_factory=dict)
    _name_candidates: dict[str, set[str]] = field(default_factory=dict)
    _corporate_actions: dict[str, CorporateAction] = field(default_factory=dict)

    def register(self, issuer: Issuer) -> None:
        if not isinstance(issuer, Issuer):
            raise TypeError("issuer registry accepts only Issuer records")
        if issuer.issuer_id in self._issuers:
            raise ValueError(f"duplicate issuer_id: {issuer.issuer_id}")
        if issuer.lei and issuer.lei in self._lei_owners:
            raise ValueError(f"LEI already assigned: {issuer.lei}")
        keys = [listing.listing_key for listing in issuer.listings]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate listing inside issuer")
        conflicts = [key for key in keys if key in self._listing_owners]
        if conflicts:
            raise ValueError(f"listing already assigned: {conflicts[0]}")
        self._issuers[issuer.issuer_id] = issuer
        if issuer.lei:
            self._lei_owners[issuer.lei] = issuer.issuer_id
        for key in keys:
            self._listing_owners[key] = issuer.issuer_id
        for name in (issuer.legal_name, *issuer.aliases):
            normalized = normalize_name(name)
            if normalized:
                self._name_candidates.setdefault(normalized, set()).add(issuer.issuer_id)

    def get(self, issuer_id: str) -> Issuer | None:
        return self._issuers.get(issuer_id)

    def owner_of(self, listing: Listing) -> str | None:
        return self._listing_owners.get(listing.listing_key)

    def owner_of_lei(self, lei: str) -> str | None:
        return self._lei_owners.get(lei)

    def find_name_candidates(self, name: str) -> tuple[str, ...]:
        """Return candidates only; never merge or select on fuzzy name alone."""
        return tuple(sorted(self._name_candidates.get(normalize_name(name), set())))

    def record_corporate_action(self, action: CorporateAction) -> None:
        if not isinstance(action, CorporateAction):
            raise TypeError("corporate action registry accepts only CorporateAction records")
        if action.action_id in self._corporate_actions:
            raise ValueError(f"duplicate corporate action: {action.action_id}")
        if action.predecessor_issuer_id not in self._issuers or action.successor_issuer_id not in self._issuers:
            raise ValueError("both issuer records must exist before linking a corporate action")
        self._corporate_actions[action.action_id] = action

    def corporate_actions_for(self, issuer_id: str) -> tuple[CorporateAction, ...]:
        return tuple(a for a in self._corporate_actions.values()
                     if issuer_id in (a.predecessor_issuer_id, a.successor_issuer_id))

    def __len__(self) -> int:
        return len(self._issuers)
