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
        if not self.source_name.strip() or not self.market.strip() or not self.source_url.strip():
            raise ValueError("adapter batch requires source, market and source URL")
        if self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("retrieved_at must be timezone-aware")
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
