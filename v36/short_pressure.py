"""Typed, provenance-preserving short-position and short-flow observations.

Short interest is a point-in-time position; daily short volume is trading flow.
They are deliberately represented separately. This module does not estimate a
squeeze probability or combine data with different observation dates.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from typing import Sequence
from urllib.parse import urlparse


def _validate_source_url(value: str) -> None:
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("source_url must be an absolute HTTPS URL")


def _nonnegative_int(name: str, value: int) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


@dataclass(frozen=True)
class ShortInterestObservation:
    """Reported open short position at a settlement date (stock, not flow)."""

    settlement_date: date
    shares_short: int
    source_url: str
    published_date: date | None = None
    float_shares: int | None = None
    average_daily_volume: int | None = None
    source_name: str = "FINRA"

    def __post_init__(self) -> None:
        _nonnegative_int("shares_short", self.shares_short)
        if self.float_shares is not None:
            _nonnegative_int("float_shares", self.float_shares)
            if self.float_shares == 0:
                raise ValueError("float_shares must be positive when supplied")
        if self.average_daily_volume is not None:
            _nonnegative_int("average_daily_volume", self.average_daily_volume)
            if self.average_daily_volume == 0:
                raise ValueError("average_daily_volume must be positive when supplied")
        if self.published_date and self.published_date < self.settlement_date:
            raise ValueError("published_date cannot precede settlement_date")
        _validate_source_url(self.source_url)

    @property
    def short_pct_float(self) -> float | None:
        if self.float_shares is None:
            return None
        return self.shares_short / self.float_shares * 100.0

    @property
    def days_to_cover(self) -> float | None:
        if self.average_daily_volume is None:
            return None
        return self.shares_short / self.average_daily_volume


@dataclass(frozen=True)
class DailyShortVolumeObservation:
    """Daily short-sale flow; it is not an outstanding short position."""

    trade_date: date
    short_volume: int
    total_volume: int
    source_url: str
    short_exempt_volume: int | None = None
    source_name: str = "FINRA_REGSHO"
    off_exchange_only: bool = True

    def __post_init__(self) -> None:
        _nonnegative_int("short_volume", self.short_volume)
        _nonnegative_int("total_volume", self.total_volume)
        if self.total_volume == 0 and self.short_volume != 0:
            raise ValueError("short_volume cannot exceed zero total_volume")
        if self.short_volume > self.total_volume:
            raise ValueError("short_volume cannot exceed total_volume")
        if self.short_exempt_volume is not None:
            _nonnegative_int("short_exempt_volume", self.short_exempt_volume)
            if self.short_exempt_volume > self.total_volume:
                raise ValueError("short_exempt_volume cannot exceed total_volume")
        _validate_source_url(self.source_url)

    @property
    def short_volume_pct(self) -> float | None:
        if self.total_volume == 0:
            return None
        return self.short_volume / self.total_volume * 100.0


@dataclass(frozen=True)
class BorrowAvailabilityObservation:
    """Broker/lender snapshot; availability is provider-specific, not market-wide."""

    observed_at: datetime
    borrow_fee_pct: float | None
    shares_available: int | None
    source_url: str
    provider: str

    def __post_init__(self) -> None:
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware")
        if self.borrow_fee_pct is not None:
            if (
                isinstance(self.borrow_fee_pct, bool)
                or not isinstance(self.borrow_fee_pct, (int, float))
                or not isfinite(self.borrow_fee_pct)
                or self.borrow_fee_pct < 0
            ):
                raise ValueError("borrow_fee_pct must be finite and non-negative or None")
        if self.shares_available is not None:
            _nonnegative_int("shares_available", self.shares_available)
        if not self.provider.strip():
            raise ValueError("provider is required")
        _validate_source_url(self.source_url)


@dataclass(frozen=True)
class ShortPressureSnapshot:
    """Separate source observations; no composite score or squeeze prediction."""

    as_of: date
    short_interest: ShortInterestObservation | None = None
    daily_short_volume: tuple[DailyShortVolumeObservation, ...] = ()
    borrow: BorrowAvailabilityObservation | None = None
    limitations: tuple[str, ...] = (
        "Short volume is trading flow and must not be added to short interest.",
        "Borrow availability and fee are specific to the named provider.",
        "No squeeze probability or directional trading signal is calculated.",
    )

    def __post_init__(self) -> None:
        if self.short_interest and self.short_interest.settlement_date > self.as_of:
            raise ValueError("short-interest settlement date cannot be after as_of")
        if any(row.trade_date > self.as_of for row in self.daily_short_volume):
            raise ValueError("daily short-volume trade date cannot be after as_of")
        if self.borrow and self.borrow.observed_at.date() > self.as_of:
            raise ValueError("borrow observation cannot be after as_of")
        dates = [row.trade_date for row in self.daily_short_volume]
        if len(dates) != len(set(dates)):
            raise ValueError("daily short-volume dates must be unique")


def short_interest_change_pct(
    previous: ShortInterestObservation,
    current: ShortInterestObservation,
) -> float | None:
    """Return change between two ordered settlement snapshots; never forecast."""
    if current.settlement_date <= previous.settlement_date:
        raise ValueError("current settlement date must be later than previous")
    if previous.shares_short == 0:
        return None
    return (current.shares_short - previous.shares_short) / previous.shares_short * 100.0


def aggregate_short_volume_ratio_pct(
    observations: Sequence[DailyShortVolumeObservation],
) -> float | None:
    """Return a volume-weighted ratio over distinct sessions, not mean daily ratios."""
    if not observations:
        return None
    dates = [row.trade_date for row in observations]
    if len(dates) != len(set(dates)):
        raise ValueError("daily short-volume dates must be unique")
    total_volume = sum(row.total_volume for row in observations)
    if total_volume == 0:
        return None
    total_short_volume = sum(row.short_volume for row in observations)
    return total_short_volume / total_volume * 100.0
