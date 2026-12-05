"""Instrument ledger. Keyword hits never become share-count estimates."""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable
from .models import DilutionInstrument

@dataclass(frozen=True)
class DilutionSummary:
    disclosed_instruments: int
    known_underlying_shares: int | None
    fully_diluted_shares: int | None
    status: str
    limitations: tuple[str, ...]


def summarize_instruments(instruments: Iterable[DilutionInstrument], basic_shares: int | None) -> DilutionSummary:
    items = list(instruments)
    if basic_shares is not None and basic_shares < 0:
        raise ValueError("basic shares cannot be negative")
    known = sum(i.quantity for i in items if i.quantity is not None)
    all_quantities_known = all(i.quantity is not None for i in items)
    all_verified = all(i.verified for i in items)
    if not items:
        return DilutionSummary(0, 0, None, "NO_INSTRUMENTS_RECONCILED", ("No instrument-level evidence supplied",))
    limitations=[]
    if not all_quantities_known: limitations.append("One or more instrument quantities are unknown")
    if not all_verified: limitations.append("One or more instruments are not verified against source documents")
    if any(i.strike_price is None for i in items): limitations.append("One or more strike prices are unknown")
    if basic_shares is None: limitations.append("Basic shares outstanding are missing")
    complete = all_quantities_known and all_verified and all(i.strike_price is not None for i in items) and basic_shares is not None
    # This is a simple gross-share ledger only; treasury-stock method, convertibles,
    # contingencies and overlapping registrations require instrument-specific treatment.
    fd = basic_shares + known if complete else None
    status = "GROSS_SHARE_LEDGER_COMPLETE" if complete else "PARTIAL_RECONCILIATION"
    if complete: limitations.append("Gross share count only; not GAAP diluted EPS or treasury-stock-method capitalization")
    return DilutionSummary(len(items), known if all_quantities_known else None, fd, status, tuple(limitations))
