"""Contracts shared by exchange/company-data adapters; no network client is embedded."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from .issuers import Issuer


@dataclass(frozen=True)
class AdapterBatch:
    source_name: str
    market: str
    retrieved_at: datetime
    source_url: str
    issuers: tuple[Issuer, ...]
    warnings: tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.source_name, str) or not self.source_name.strip():
            raise ValueError("adapter batch requires a source name")
        if not isinstance(self.market, str) or not self.market.strip():
            raise ValueError("adapter batch requires a market")
        if not isinstance(self.source_url, str) or not self.source_url.startswith("https://"):
            raise ValueError("adapter batch source URL must use HTTPS")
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
