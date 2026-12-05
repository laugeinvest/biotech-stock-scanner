"""Explicit US-GAAP metric candidate selection; never silently equates tags or periods."""
from __future__ import annotations
from dataclasses import dataclass
from .sec_xbrl import SecXbrlFact

CASH_CONCEPTS = (
    "CashAndCashEquivalentsAtCarryingValue",
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
)
OPERATING_CASH_FLOW_CONCEPTS = (
    "NetCashProvidedByUsedInOperatingActivities",
)


@dataclass(frozen=True)
class MetricCandidate:
    metric: str
    fact: SecXbrlFact
    interpretation_warning: str


def select_metric_candidates(facts: tuple[SecXbrlFact, ...], metric: str) -> tuple[MetricCandidate, ...]:
    if metric == "cash":
        concepts=CASH_CONCEPTS
        warning="Check restricted-cash composition and balance-sheet context before treating as available cash"
    elif metric == "operating_cash_flow":
        concepts=OPERATING_CASH_FLOW_CONCEPTS
        warning="SEC facts may be year-to-date for interim filings; derive quarterly flow only from comparable periods"
    else:
        raise ValueError(f"Unsupported SEC metric: {metric}")
    selected=[]
    for fact in facts:
        if fact.taxonomy=="us-gaap" and fact.concept in concepts:
            selected.append(MetricCandidate(metric,fact,warning))
    return tuple(sorted(selected,key=lambda item:(item.fact.end,item.fact.filed or "",item.fact.concept),reverse=True))
