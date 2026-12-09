"""Contracts shared by exchange/company-data adapters; no network client is embedded."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from urllib.parse import urlparse
from .issuers import Issuer


@dataclass(frozen=True)
class AdapterBatch:
    source_name: str
    market: str
    retrieved_at: datetime
    source_url: str
    issuers: tuple[Issuer, ...]
    warnings: tuple[str, ...] = ()
    discovered_records: int | None = None
    rejected_records: int = 0

    def __post_init__(self):
        if not isinstance(self.source_name, str) or not self.source_name.strip():
            raise ValueError("adapter batch requires a source name")
        if not isinstance(self.market, str) or not self.market.strip():
            raise ValueError("adapter batch requires a market")
        if not isinstance(self.source_url, str):
            raise ValueError("adapter batch source URL must be an HTTPS URL")
        parsed_source_url = urlparse(self.source_url)
        if (
            parsed_source_url.scheme.casefold() != "https"
            or not parsed_source_url.hostname
            or parsed_source_url.username is not None
            or parsed_source_url.password is not None
        ):
            raise ValueError("adapter batch source URL must be an absolute HTTPS URL without credentials")
        if (not isinstance(self.retrieved_at, datetime)
                or self.retrieved_at.tzinfo is None
                or self.retrieved_at.utcoffset() is None):
            raise ValueError("retrieved_at must be a timezone-aware datetime")
        if not isinstance(self.issuers, tuple) or any(
            not isinstance(issuer, Issuer) for issuer in self.issuers
        ):
            raise TypeError("adapter batch issuers must be a tuple of Issuer records")
        if not isinstance(self.warnings, tuple) or any(
            not isinstance(warning, str) for warning in self.warnings
        ):
            raise TypeError("adapter batch warnings must be a tuple of strings")
        ids=[issuer.issuer_id for issuer in self.issuers]
        if len(ids) != len(set(ids)):
            raise ValueError("adapter batch contains duplicate issuer IDs")
        if (not isinstance(self.rejected_records, int)
                or isinstance(self.rejected_records, bool) or self.rejected_records < 0):
            raise ValueError("adapter rejected_records must be a non-negative integer")
        discovered = self.discovered_records
        if discovered is None:
            discovered = len(self.issuers) + self.rejected_records
            object.__setattr__(self, "discovered_records", discovered)
        if (not isinstance(discovered, int) or isinstance(discovered, bool)
                or discovered < len(self.issuers) + self.rejected_records):
            raise ValueError("adapter discovered_records must cover accepted and rejected records")


class MarketAdapter(Protocol):
    """Implementations should be read-only and preserve raw source references."""
    source_name: str
    market: str

    def fetch_issuers(self) -> AdapterBatch:
        """Fetch one bounded issuer-universe batch with retrieval provenance."""
        ...


def validate_batch_scope(batch: AdapterBatch, expected_market: str) -> AdapterBatch:
    if batch.market.upper() != expected_market.upper():
        raise ValueError(f"market mismatch: expected {expected_market}, got {batch.market}")
    return batch
