"""Compare reported warrant balances across SEC filing periods.

A balance delta is an observation only. It is not automatically classified as
issuance, exercise, expiry, cancellation, split adjustment or reclassification.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from v36.warrant_table import WarrantBalanceTable


def _period_date(value: str):
    for fmt in ("%B %d, %Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"unsupported warrant period date: {value}")


@dataclass(frozen=True)
class WarrantBalanceChange:
    label: str
    prior_quantity: int
    current_quantity: int
    absolute_change: int
    percentage_change: float | None
    status: str = "OBSERVED_BALANCE_CHANGE_CAUSE_NOT_ATTRIBUTED"


@dataclass(frozen=True)
class WarrantHistoryComparison:
    prior_period: str
    current_period: str
    changes: tuple[WarrantBalanceChange, ...]
    unmatched_prior_labels: tuple[str, ...]
    unmatched_current_labels: tuple[str, ...]
    status: str = "REQUIRES_EVENT_LEVEL_RECONCILIATION"


def compare_warrant_tables(
    prior: WarrantBalanceTable,
    current: WarrantBalanceTable,
) -> WarrantHistoryComparison:
    """Compare same-labelled warrant rows between sequential filing tables."""
    if prior.current_period == current.current_period:
        raise ValueError("tables must represent different current periods")
    if _period_date(prior.current_period) >= _period_date(current.current_period):
        raise ValueError("prior table must precede current table")
    prior_rows = {
        row.label.casefold(): row
        for row in prior.rows
        if row.label.casefold() != "grand total"
    }
    current_rows = {
        row.label.casefold(): row
        for row in current.rows
        if row.label.casefold() != "grand total"
    }
    changes: list[WarrantBalanceChange] = []
    for key in sorted(prior_rows.keys() & current_rows.keys()):
        old = prior_rows[key].current_quantity
        new = current_rows[key].current_quantity
        delta = new - old
        pct = (delta / old * 100.0) if old else None
        changes.append(WarrantBalanceChange(
            label=current_rows[key].label,
            prior_quantity=old,
            current_quantity=new,
            absolute_change=delta,
            percentage_change=pct,
        ))
    return WarrantHistoryComparison(
        prior_period=prior.current_period,
        current_period=current.current_period,
        changes=tuple(changes),
        unmatched_prior_labels=tuple(sorted(prior_rows.keys() - current_rows.keys())),
        unmatched_current_labels=tuple(sorted(current_rows.keys() - prior_rows.keys())),
    )
