"""Conservative cash-runway calculations for V36.

Runway is calculated only from verified cash and operating-cash-flow inputs
expressed in the same currency. Unknown or unverified inputs remain unknown.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit


@dataclass(frozen=True)
class CashRunwayInput:
    cash_balance: float
    currency: str
    cash_as_of: date
    operating_cash_flow: float
    operating_period_months: int
    cash_source_url: str
    burn_source_url: str
    cash_verified: bool
    burn_verified: bool


@dataclass(frozen=True)
class CashRunwayResult:
    status: str
    currency: str
    cash_balance: float | None
    monthly_burn: float | None
    runway_months: float | None
    cash_as_of: str | None
    warnings: tuple[str, ...]


def _valid_https_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and not any(ch.isspace() for ch in value)
        )
    except ValueError:
        return False


def calculate_cash_runway(data: CashRunwayInput, as_of: date) -> CashRunwayResult:
    """Return runway only when both inputs are verified and internally consistent.

    operating_cash_flow follows the accounting sign convention: negative means
    cash used; zero or positive means no operating cash burn in that period.
    """
    currency = data.currency.strip().upper()
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError("currency must be a three-letter currency code")
    if data.cash_balance < 0:
        raise ValueError("cash_balance cannot be negative")
    if data.operating_period_months <= 0:
        raise ValueError("operating_period_months must be positive")
    if data.cash_as_of > as_of:
        raise ValueError("cash_as_of cannot be after the scan date")

    warnings: list[str] = []
    if not _valid_https_url(data.cash_source_url):
        warnings.append("CASH_SOURCE_URL_INVALID")
    if not _valid_https_url(data.burn_source_url):
        warnings.append("BURN_SOURCE_URL_INVALID")
    if not data.cash_verified:
        warnings.append("CASH_NOT_VERIFIED")
    if not data.burn_verified:
        warnings.append("OPERATING_CASH_FLOW_NOT_VERIFIED")

    if warnings:
        return CashRunwayResult(
            "UNVERIFIED", currency, None, None, None, data.cash_as_of.isoformat(),
            tuple(warnings),
        )

    if data.cash_balance == 0:
        return CashRunwayResult(
            "ZERO_CASH", currency, 0.0, None, 0.0, data.cash_as_of.isoformat(), (),
        )

    if data.operating_cash_flow >= 0:
        return CashRunwayResult(
            "CASH_GENERATIVE", currency, data.cash_balance, 0.0, None,
            data.cash_as_of.isoformat(), (),
        )

    monthly_burn = (-data.operating_cash_flow) / data.operating_period_months
    if monthly_burn <= 0:
        raise ValueError("monthly burn must be positive for a negative cash flow")
    return CashRunwayResult(
        "CALCULATED", currency, data.cash_balance, round(monthly_burn, 2),
        round(data.cash_balance / monthly_burn, 2), data.cash_as_of.isoformat(), (),
    )
