"""Conservative runway calculation. Inputs must be comparable and source-backed."""
from __future__ import annotations
from decimal import Decimal
from typing import Iterable
from .models import FinancialFact, RunwayResult


def calculate_runway(cash: FinancialFact | None, quarterly_burn: Iterable[FinancialFact]) -> RunwayResult:
    burns = list(quarterly_burn)
    if cash is None:
        return RunwayResult(None, "UNKNOWN", None, "Cash fact missing")
    if not cash.verified:
        return RunwayResult(None, "UNVERIFIED", cash.currency, "Cash source not verified")
    if cash.unit != "cash":
        return RunwayResult(None, "INCOMPARABLE", cash.currency, "Cash balance unit required")
    if not burns:
        return RunwayResult(None, "UNKNOWN", cash.currency, "No operating cash-flow facts")
    if any(not b.verified for b in burns):
        return RunwayResult(None, "UNVERIFIED", cash.currency, "At least one burn fact is unverified")
    if any(b.currency != cash.currency for b in burns):
        return RunwayResult(None, "INCOMPARABLE", cash.currency, "Currency mismatch; convert only with dated FX evidence")
    if any(b.unit != "cash_flow" for b in burns):
        return RunwayResult(None, "INCOMPARABLE", cash.currency, "Cash-flow units required")
    if any(b.period_end > cash.period_end for b in burns):
        return RunwayResult(None, "INCOMPARABLE", cash.currency, "Burn period ends after cash balance date")
    period_ends = [b.period_end for b in burns]
    if len(set(period_ends)) != len(period_ends):
        return RunwayResult(None, "INCOMPARABLE", cash.currency, "Duplicate cash-flow periods would double-count evidence")
    avg_quarterly_flow = sum((b.value for b in burns), Decimal("0")) / Decimal(len(burns))
    if avg_quarterly_flow >= 0:
        return RunwayResult(None, "CASH_GENERATIVE", cash.currency, "Average supplied operating cash flow is non-negative")
    monthly_burn = -avg_quarterly_flow / Decimal("3")
    if monthly_burn <= 0:
        return RunwayResult(None, "UNKNOWN", cash.currency, "Monthly burn is not positive")
    return RunwayResult((cash.value / monthly_burn).quantize(Decimal("0.1")), "ESTIMATED", cash.currency, "Based on average supplied quarterly cash flow; period continuity is not inferred")
