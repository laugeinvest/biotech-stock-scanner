"""Conservative, evidence-aware dilution calculations for V36.

This module deliberately refuses to turn unknown financing terms into zero shares.
It is a research control, not a legal interpretation of securities documents.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable, Optional
from urllib.parse import urlsplit


@dataclass(frozen=True)
class DilutionInstrument:
    instrument_id: str
    instrument_type: str
    source_url: str
    shares_if_converted: Optional[int] = None
    expiration_date: Optional[date] = None
    status: str = "ACTIVE"
    notes: str = ""


@dataclass(frozen=True)
class DilutionResult:
    basic_shares: int
    known_incremental_shares: int
    fully_diluted_shares: Optional[int]
    unresolved_instruments: tuple[str, ...]
    excluded_expired_instruments: tuple[str, ...]
    duplicate_instrument_ids: tuple[str, ...]
    complete: bool


def calculate_dilution(
    basic_shares: int,
    instruments: Iterable[DilutionInstrument],
    as_of: date,
) -> DilutionResult:
    """Calculate known dilution; return FD shares only when every active item is quantified."""
    if not isinstance(basic_shares, int) or isinstance(basic_shares, bool) or basic_shares <= 0:
        raise ValueError("basic_shares must be a positive integer")

    items = tuple(instruments)
    seen: set[str] = set()
    duplicates: list[str] = []
    unresolved: list[str] = []
    expired: list[str] = []
    known_incremental = 0

    for item in items:
        key = item.instrument_id.strip()
        if not key:
            unresolved.append("<missing instrument_id>")
            continue
        if key in seen:
            duplicates.append(key)
            continue
        seen.add(key)

        status = item.status.upper().strip()
        if status in {"CANCELLED", "EXERCISED_SETTLED", "RETIRED"}:
            continue
        if status == "EXPIRED":
            expired.append(key)
            continue
        if status != "ACTIVE":
            unresolved.append(key)
            continue
        if item.instrument_type.upper().strip() not in {
            "WARRANT", "OPTION", "CONVERTIBLE_NOTE", "CONVERTIBLE_PREFERRED",
            "ATM", "EQUITY_LINE", "OTHER",
        }:
            unresolved.append(key)
            continue
        if item.expiration_date is not None:
            if not isinstance(item.expiration_date, date):
                unresolved.append(key)
                continue
            if item.expiration_date < as_of:
                expired.append(key)
                continue
        parsed_source = urlsplit(item.source_url)
        if parsed_source.scheme != "https" or not parsed_source.hostname:
            unresolved.append(key)
            continue
        if (
            not isinstance(item.shares_if_converted, int)
            or isinstance(item.shares_if_converted, bool)
            or item.shares_if_converted < 0
        ):
            unresolved.append(key)
            continue
        known_incremental += item.shares_if_converted

    complete = not unresolved and not duplicates
    return DilutionResult(
        basic_shares=basic_shares,
        known_incremental_shares=known_incremental,
        fully_diluted_shares=(basic_shares + known_incremental) if complete else None,
        unresolved_instruments=tuple(sorted(set(unresolved))),
        excluded_expired_instruments=tuple(sorted(set(expired))),
        duplicate_instrument_ids=tuple(sorted(set(duplicates))),
        complete=complete,
    )
