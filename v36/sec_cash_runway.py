"""Conservative cash-runway derivation from period-specific SEC XBRL facts.

Runway is UNKNOWN unless a recent cash balance and at least two comparable,
contiguous quarterly operating-cash-flow periods are available.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable

from .sec_xbrl import SecXbrlFact

# Only an explicitly unrestricted cash concept can support available-liquidity
# runway. The combined cash-plus-restricted-cash concept is intentionally excluded:
# without a separately reported restricted amount, immediately available cash
# cannot be established conservatively.
_CASH_CONCEPTS = {"CashAndCashEquivalentsAtCarryingValue"}
_OCF_CONCEPT = "NetCashProvidedByUsedInOperatingActivities"


@dataclass(frozen=True)
class CashRunwayAssessment:
    status: str
    cash_value: Decimal | None
    average_daily_burn: Decimal | None
    runway_months: Decimal | None
    cash_period_end: str | None
    burn_period_ends: tuple[str, ...]
    source_urls: tuple[str, ...]
    reason: str


def assess_cash_runway(
    facts: Iterable[SecXbrlFact],
    as_of: str,
    *,
    max_cash_age_days: int = 150,
    max_burn_age_days: int = 240,
    min_quarters: int = 2,
    max_quarters: int = 4,
    max_period_gap_days: int = 14,
) -> CashRunwayAssessment:
    """Calculate months of cash only from comparable USD SEC XBRL observations.

    Quarterly burn uses negative operating cash flow over the reported duration.
    Positive OCF quarters do not count as burn. If the recent-period sample does
    not contain the required number of negative quarters, runway remains UNKNOWN.
    This is a mechanical historical cash-burn indicator, not a forecast.
    """
    as_of_date = date.fromisoformat(as_of)
    if as_of_date.isoformat() != as_of:
        raise ValueError("as_of must be a canonical ISO date")
    if (isinstance(max_cash_age_days, bool) or not isinstance(max_cash_age_days, int)
            or max_cash_age_days < 0):
        raise ValueError("max_cash_age_days must be a non-negative integer")
    if (isinstance(max_burn_age_days, bool) or not isinstance(max_burn_age_days, int)
            or max_burn_age_days < 0):
        raise ValueError("max_burn_age_days must be a non-negative integer")
    if (isinstance(min_quarters, bool) or not isinstance(min_quarters, int)
            or min_quarters < 2):
        raise ValueError("min_quarters must be an integer >= 2")
    if (isinstance(max_quarters, bool) or not isinstance(max_quarters, int)
            or max_quarters < min_quarters):
        raise ValueError("max_quarters must be an integer >= min_quarters")
    if (isinstance(max_period_gap_days, bool) or not isinstance(max_period_gap_days, int)
            or max_period_gap_days < 0):
        raise ValueError("max_period_gap_days must be a non-negative integer")

    rows = tuple(facts)
    if any(not isinstance(item, SecXbrlFact) for item in rows):
        raise TypeError("facts must contain only SecXbrlFact observations")
    # Point-in-time reports must not use facts retrieved after their as-of date,
    # even when the SEC filing date and accounting period predate that cutoff.
    rows = tuple(item for item in rows if item.retrieved_at.date() <= as_of_date)

    cash = [
        item for item in rows
        if item.taxonomy == "us-gaap" and item.concept in _CASH_CONCEPTS
        and item.unit == "USD" and item.start is None
        and item.value > 0 and item.form in {"10-Q", "10-K"}
        and date.fromisoformat(item.end) <= as_of_date
        and (as_of_date - date.fromisoformat(item.end)).days <= max_cash_age_days
    ]
    if not cash:
        return _unknown("No recent positive USD cash balance fact with acceptable provenance")
    # If multiple unrestricted observations share a period, use the latest filed
    # observation. Restricted-plus-unrestricted totals never enter this candidate
    # set, so they cannot silently inflate available liquidity.
    cash.sort(key=lambda item: (
        item.end,
        item.filed or "",
        item.concept == "CashAndCashEquivalentsAtCarryingValue",
    ))
    latest_cash = cash[-1]

    ocf = [
        item for item in rows
        if item.taxonomy == "us-gaap" and item.concept == _OCF_CONCEPT
        and item.unit == "USD" and item.start is not None
        and item.form == "10-Q" and item.value < 0
        and date.fromisoformat(item.end) <= as_of_date
        and (as_of_date - date.fromisoformat(item.end)).days <= max_burn_age_days
        and 70 <= (date.fromisoformat(item.end) - date.fromisoformat(item.start)).days <= 110
        and item.end <= latest_cash.end
    ]
    # Keep one observation per reported period; avoid duplicate amendments and
    # overlapping contexts by choosing the latest filed observation per interval.
    periods: dict[tuple[str, str], SecXbrlFact] = {}
    for item in ocf:
        key = (item.start, item.end)
        current = periods.get(key)
        if current is None or (item.filed or "") > (current.filed or ""):
            periods[key] = item
    ordered = sorted(periods.values(), key=lambda item: (item.end, item.start))[-max_quarters:]
    non_overlapping = []
    for item in ordered:
        if non_overlapping and date.fromisoformat(item.start) < date.fromisoformat(non_overlapping[-1].end):
            continue
        non_overlapping.append(item)

    # A sparse set of old and recent quarters must not be averaged as if it
    # represented continuous burn. Keep only the contiguous suffix ending at
    # the latest reported quarter; otherwise runway would silently ignore gaps.
    contiguous = [non_overlapping[-1]] if non_overlapping else []
    for item in reversed(non_overlapping[:-1]):
        next_period = contiguous[0]
        gap_days = (
            date.fromisoformat(next_period.start)
            - date.fromisoformat(item.end)
        ).days - 1
        if gap_days < 0 or gap_days > max_period_gap_days:
            break
        contiguous.insert(0, item)
    if len(contiguous) < min_quarters:
        return _unknown(
            "Insufficient contiguous recent quarterly negative operating-cash-flow facts"
        )
    non_overlapping = contiguous

    total_burn = sum((-item.value for item in non_overlapping), Decimal("0"))
    total_days = sum(
        (date.fromisoformat(item.end) - date.fromisoformat(item.start)).days
        for item in non_overlapping
    )
    if total_days <= 0 or total_burn <= 0:
        return _unknown("Quarterly operating cash burn cannot be established")
    daily_burn = total_burn / Decimal(total_days)
    months = (latest_cash.value / daily_burn) / Decimal("30.4375")
    urls = tuple(sorted({latest_cash.source_url, *(item.source_url for item in non_overlapping)}))
    return CashRunwayAssessment(
        status="ESTIMATED_HISTORICAL_RUN_RATE",
        cash_value=latest_cash.value,
        average_daily_burn=daily_burn,
        runway_months=months,
        cash_period_end=latest_cash.end,
        burn_period_ends=tuple(item.end for item in non_overlapping),
        source_urls=urls,
        reason="Historical quarterly operating cash burn; not a forecast and excludes financing assumptions",
    )


def _unknown(reason: str) -> CashRunwayAssessment:
    return CashRunwayAssessment(
        status="UNKNOWN", cash_value=None, average_daily_burn=None,
        runway_months=None, cash_period_end=None, burn_period_ends=(),
        source_urls=(), reason=reason,
    )
