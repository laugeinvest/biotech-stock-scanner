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

CAPEX_CONCEPTS = ("PaymentsToAcquirePropertyPlantAndEquipment",)
DEBT_CONCEPTS = (
    "LongTermDebtCurrent",
    "LongTermDebtNoncurrent",
    "LongTermDebtAndFinanceLeaseObligationsCurrent",
    "LongTermDebtAndFinanceLeaseObligationsNoncurrent",
    "LongTermDebt",
    "LongTermDebtAndFinanceLeaseObligations",
)
SHARE_COUNT_CONCEPTS = (
    "EntityCommonStockSharesOutstanding",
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

def select_instant_candidates(facts: tuple[SecXbrlFact,...], metric: str) -> tuple[MetricCandidate,...]:
    """Select balance-sheet instant facts only; duration facts are never treated as balances."""
    mapping={
        "debt":(DEBT_CONCEPTS,"Debt tags may be components; avoid summing overlapping current/total concepts."),
        "shares":(SHARE_COUNT_CONCEPTS,"Share-count tags can reflect different classes or dates; reconcile to cover-page disclosures."),
    }
    if metric not in mapping:
        raise ValueError(f"Unsupported instant metric: {metric}")
    concepts,warning=mapping[metric]
    allowed_units = {"shares"} if metric == "shares" else None
    rows=[MetricCandidate(metric,fact,warning) for fact in facts
          if fact.taxonomy=="us-gaap" and fact.concept in concepts and fact.start is None
          and (fact.unit in allowed_units if allowed_units is not None else len(fact.unit)==3 and fact.unit.isalpha() and fact.unit.isupper())]
    return tuple(sorted(rows,key=lambda x:(x.fact.end,x.fact.filed or "",x.fact.concept),reverse=True))


def select_latest_instant_candidates(facts: tuple[SecXbrlFact,...], metric: str) -> tuple[MetricCandidate,...]:
    """Return only facts from the newest reporting date, retaining same-date alternatives."""
    rows=select_instant_candidates(facts,metric)
    if not rows:
        return ()
    latest_end=max(row.fact.end for row in rows)
    latest=[row for row in rows if row.fact.end==latest_end]
    # Keep one latest-filed observation per concept/unit. Distinct concepts remain separate
    # because they may be components or overlapping disclosures and must not be added blindly.
    grouped={}
    for row in latest:
        key=(row.fact.concept,row.fact.unit)
        grouped.setdefault(key,[]).append(row)
    chosen=[]
    for key,group in grouped.items():
        latest_filed=max((row.fact.filed or "") for row in group)
        chosen.extend(row for row in group if (row.fact.filed or "")==latest_filed)
    return tuple(sorted(chosen,key=lambda row:(row.fact.concept,row.fact.unit,row.fact.accession_number or "")))
