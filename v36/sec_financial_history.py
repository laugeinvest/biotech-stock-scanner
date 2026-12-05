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
from .sec_debt import DebtPosition, reconcile_debt_position
from .sec_share_count import ShareCountPosition, reconcile_share_count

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
    debt_position: DebtPosition
    share_count_position: ShareCountPosition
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
    debt_position=reconcile_debt_position(debt)
    share_count_position=reconcile_share_count(shares)
    warnings=[]
    if cash is None: warnings.append("No eligible instant cash-balance fact found")
    else: warnings.append(cash.warning)
    if not operating: warnings.append("No unambiguous quarterly operating cash-flow history")
    if not free: warnings.append("Free cash flow unavailable: aligned operating cash flow and capex are both required")
    if not debt: warnings.append("No eligible instant debt candidates found")
    elif debt_position.status not in {"RECONCILED","REPORTED"}: warnings.append(debt_position.warning)
    if not shares: warnings.append("No eligible instant share-count candidates found")
    elif share_count_position.status!="CANDIDATE": warnings.append(share_count_position.warning)
    if any(f.taxonomy!="us-gaap" for f in facts):
        warnings.append("Non-US-GAAP facts were supplied but not included in this initial SEC financial profile")
    coverage="PARTIAL" if warnings else "CANDIDATES_AVAILABLE_REVIEW_REQUIRED"
    return SecFinancialHistory(cik,cash,operating,free,operating_trend,fcf_trend,
        debt,shares,debt_position,share_count_position,len(facts),coverage,tuple(warnings))


def financial_history_quality_checks(history: SecFinancialHistory) -> tuple[str,...]:
    """Return deterministic review flags; never promote extracted candidates to verified facts."""
    flags=[]
    if not history.cik:
        flags.append("MISSING_CIK")
    if history.cash_balance is not None and history.cash_balance.as_of < max(
        (item.end for item in history.operating_cash_flow_quarters), default=history.cash_balance.as_of
    ):
        flags.append("CASH_BALANCE_OLDER_THAN_LATEST_CASH_FLOW")
    if history.cash_balance is not None and history.cash_balance.unit not in {
        "USD","EUR","GBP","CAD","AUD","JPY","KRW","CNY","CHF"
    }:
        flags.append("CASH_CURRENCY_NOT_SUPPORTED_FOR_RUNWAY")
    if history.debt_candidates:
        debt_units={item.fact.unit for item in history.debt_candidates}
        if len(debt_units)>1:
            flags.append("DEBT_CANDIDATES_HAVE_MIXED_CURRENCIES")
    if history.share_count_candidates:
        share_dates={item.fact.end for item in history.share_count_candidates}
        if len(share_dates)>1:
            flags.append("SHARE_COUNT_CANDIDATES_HAVE_MIXED_DATES")
    if history.free_cash_flow_quarters and not history.operating_cash_flow_quarters:
        flags.append("FCF_WITHOUT_OPERATING_CASH_FLOW_HISTORY")
    return tuple(flags)


from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

@dataclass(frozen=True)
class SecRunwayEstimate:
    months: Decimal | None
    status: str
    currency: str | None
    cash_as_of: object | None
    latest_quarter_end: object | None
    quarters_used: int
    reason: str

def estimate_sec_cash_runway(history: SecFinancialHistory, quarters_required: int = 4) -> SecRunwayEstimate:
    """Produce an explicitly unverified runway estimate from four contiguous CFO quarters."""
    if quarters_required < 1:
        raise ValueError("quarters_required must be positive")
    cash=history.cash_balance
    if cash is None:
        return SecRunwayEstimate(None,"UNKNOWN",None,None,None,0,"Cash balance is missing")
    if cash.value < 0:
        return SecRunwayEstimate(None,"INVALID_CASH_BALANCE",cash.unit,cash.as_of,None,0,"Cash balance is negative and requires source review")
    if cash.unit not in {"USD","EUR","GBP","CAD","AUD","JPY","KRW","CNY","CHF"}:
        return SecRunwayEstimate(None,"INCOMPARABLE",cash.unit,cash.as_of,None,0,"Cash currency is not supported")
    # Prefer free cash flow when a complete aligned quarterly series exists; otherwise
    # fall back to operating cash flow and state that capex is not reflected.
    use_fcf=False
    fcf_rows=sorted((item for item in history.free_cash_flow_quarters if item.unit==cash.unit),key=lambda x:x.end)
    if len(fcf_rows)>=quarters_required:
        fcf_recent=fcf_rows[-quarters_required:]
        if all((right.start-left.end).days==1 for left,right in zip(fcf_recent,fcf_recent[1:])):
            use_fcf=True
    if use_fcf:
        recent=fcf_recent
        flow_label="free cash flow"
    else:
        rows=sorted((item for item in history.operating_cash_flow_quarters if item.unit==cash.unit),key=lambda x:x.end)
        if rows and rows[-1].end>cash.as_of:
            return SecRunwayEstimate(None,"INCOMPARABLE",cash.unit,cash.as_of,rows[-1].end,
                len(rows),"Latest available cash-flow quarter ends after the cash-balance date")
        if len(rows)<quarters_required:
            return SecRunwayEstimate(None,"INSUFFICIENT_HISTORY",cash.unit,cash.as_of,
                rows[-1].end if rows else None,len(rows),"Not enough comparable quarterly operating cash-flow facts")
        recent=rows[-quarters_required:]
        flow_label="operating cash flow (capex not reflected)"
    if any((right.start-left.end).days!=1 for left,right in zip(recent,recent[1:])):
        return SecRunwayEstimate(None,"GAPPED_HISTORY",cash.unit,cash.as_of,recent[-1].end,
            len(recent),"Quarterly cash-flow history is not contiguous")
    if recent[-1].end>cash.as_of:
        return SecRunwayEstimate(None,"INCOMPARABLE",cash.unit,cash.as_of,recent[-1].end,
            len(recent),"Latest cash-flow quarter ends after the cash-balance date")
    average=sum((item.value for item in recent),Decimal("0"))/Decimal(len(recent))
    if average>=0:
        return SecRunwayEstimate(None,"CASH_GENERATIVE",cash.unit,cash.as_of,recent[-1].end,
            len(recent),f"Average {flow_label} is non-negative; finite burn runway is not applicable")
    monthly_burn=-average/Decimal("3")
    months=(cash.value/monthly_burn).quantize(Decimal("0.1"))
    return SecRunwayEstimate(months,"ESTIMATED_UNVERIFIED",cash.unit,cash.as_of,recent[-1].end,
        len(recent),f"Indicative only: uses average quarterly {flow_label}; SEC extraction and accounting interpretation remain unverified. "+cash.warning)
