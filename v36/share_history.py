"""Compare dated basic-share observations without guessing the cause of changes."""
from __future__ import annotations

from dataclasses import dataclass

from v36.inline_shares import SelectedSharesOutstanding


@dataclass(frozen=True)
class ShareCountChange:
    previous_shares: int
    current_shares: int
    absolute_change: int
    percentage_change: float
    previous_fact_date: str
    current_fact_date: str
    status: str
    warning: str


def compare_share_counts(
    previous: SelectedSharesOutstanding,
    current: SelectedSharesOutstanding,
) -> ShareCountChange:
    """Compare two sourced basic-share observations; do not infer cause."""
    if current.fact_date <= previous.fact_date:
        raise ValueError("current share-count fact date must be later than previous")
    if previous.shares <= 0 or current.shares <= 0:
        raise ValueError("share counts must be positive")
    delta = current.shares - previous.shares
    return ShareCountChange(
        previous_shares=previous.shares,
        current_shares=current.shares,
        absolute_change=delta,
        percentage_change=(delta / previous.shares) * 100.0,
        previous_fact_date=previous.fact_date,
        current_fact_date=current.fact_date,
        status="OBSERVED_CHANGE_CAUSE_NOT_ATTRIBUTED",
        warning="A change may reflect issuance, repurchases, conversions, splits or reporting differences; inspect filings before attribution.",
    )
