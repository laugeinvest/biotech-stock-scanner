"""Issuer-level SEC financial history assembly; missing values stay explicit."""
from __future__ import annotations
from dataclasses import dataclass
from .sec_xbrl import SecXbrlFact
from .sec_financials import (
    CashBalance, FreeCashFlowQuarter, FreeCashFlowTrend,
    select_latest_cash_balance, derive_quarterly_capex,
    derive_free_cash_flow, summarize_free_cash_flow_trend,
)
from .sec_periods import QuarterlyCashFlowFact, derive_quarterly_cash_flows, summarize_operating_cash_flow_trend
from .sec_metrics import MetricCandidate, select_latest_instant_candidates

@dataclass(frozen=True)
class SecFinancialHistory:
    cik: str
    cash_balance: CashBalance | None
    operating_cash_flow_quarters: tuple[QuarterlyCashFlowFact,...]
    free_cash_flow_quarters: tuple[FreeCashFlowQuarter,...]
    operating_cash_flow_trend: object | None
    free_cash_flow_trend: FreeCashFlowTrend | None
    debt_candidates: tuple[MetricCandidate,...]
    share_count_candidates: tuple[MetricCandidate,...]
    fact_count: int
    coverage: str
    warnings: tuple[str,...]

def build_sec_financial_history(facts: tuple[SecXbrlFact,...]) -> SecFinancialHistory:
    """Assemble evidence candidates without treating extraction as accounting verification."""
    ciks=sorted({f.cik for f in facts})
    if len(ciks)>1:
        raise ValueError("A financial history can contain facts for only one CIK")
    cik=ciks[0] if ciks else ""
    cash=select_latest_cash_balance(facts)
    operating=derive_quarterly_cash_flows(facts)
    capex=derive_quarterly_capex(facts)
    free=derive_free_cash_flow(operating,capex)
    operating_trend=summarize_operating_cash_flow_trend(facts)
    fcf_trend=summarize_free_cash_flow_trend(free)
    debt=select_latest_instant_candidates(facts,"debt")
    shares=select_latest_instant_candidates(facts,"shares")
    warnings=[]
    if cash is None: warnings.append("No eligible instant cash-balance fact found")
    else: warnings.append(cash.warning)
    if not operating: warnings.append("No unambiguous quarterly operating cash-flow history")
    if not free: warnings.append("Free cash flow unavailable: aligned operating cash flow and capex are both required")
    if not debt: warnings.append("No eligible instant debt candidates found")
    if not shares: warnings.append("No eligible instant share-count candidates found")
    if any(f.taxonomy!="us-gaap" for f in facts):
        warnings.append("Non-US-GAAP facts were supplied but not included in this initial SEC financial profile")
    coverage="PARTIAL" if warnings else "CANDIDATES_AVAILABLE_REVIEW_REQUIRED"
    return SecFinancialHistory(cik,cash,operating,free,operating_trend,fcf_trend,
        debt,shares,len(facts),coverage,tuple(warnings))
