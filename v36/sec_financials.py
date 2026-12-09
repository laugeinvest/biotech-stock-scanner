"""SEC financial-history helpers with explicit units, periods and evidence provenance."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from .sec_xbrl import SecXbrlFact
from .sec_periods import derive_quarterly_cash_flows, QuarterlyCashFlowFact

CASH_PRIORITY=("CashAndCashEquivalentsAtCarryingValue",
               "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents")
CAPEX_CONCEPTS=("PaymentsToAcquirePropertyPlantAndEquipment",)

@dataclass(frozen=True)
class CashBalance:
    value: Decimal
    unit: str
    as_of: date
    concept: str
    source_url: str
    accession_number: str | None
    warning: str

@dataclass(frozen=True)
class FreeCashFlowQuarter:
    value: Decimal
    unit: str
    start: date
    end: date
    operating_cash_flow: Decimal
    capital_expenditure: Decimal
    source_urls: tuple[str, ...]
    accession_numbers: tuple[str, ...]
    method: str

def select_latest_cash_balance(facts: tuple[SecXbrlFact,...]) -> CashBalance | None:
    candidates=[]
    for fact in facts:
        if fact.taxonomy!="us-gaap" or fact.concept not in CASH_PRIORITY or fact.start is not None:
            continue
        if len(fact.unit)!=3 or not fact.unit.isalpha() or not fact.unit.isupper():
            continue
        try: end=date.fromisoformat(fact.end)
        except (TypeError,ValueError): continue
        candidates.append(fact)
    if not candidates: return None
    candidates.sort(key=lambda f:(f.end, f.filed or "", -CASH_PRIORITY.index(f.concept)))
    chosen=candidates[-1]
    warning=("Restricted cash may be included; review filing note and availability."
             if chosen.concept==CASH_PRIORITY[1] else
             "Cash and equivalents concept selected; confirm restrictions and filing context.")
    return CashBalance(chosen.value,chosen.unit,date.fromisoformat(chosen.end),chosen.concept,
                       chosen.source_url,chosen.accession_number,warning)

def derive_quarterly_capex(facts: tuple[SecXbrlFact,...]) -> tuple[QuarterlyCashFlowFact,...]:
    """Derive capex quarters from comparable SEC duration facts; values remain reported sign."""
    selected=tuple(f for f in facts if f.taxonomy=="us-gaap" and f.concept in CAPEX_CONCEPTS)
    if not selected: return ()
    # Reuse the exact period reconciliation engine by mapping the selected concept to CFO,
    # then restore the original concept label on the normalized quarter facts.
    mapped=tuple(SecXbrlFact(f.cik,f.taxonomy,"NetCashProvidedByUsedInOperatingActivities",f.label,
        f.value,f.unit,f.start,f.end,f.form,f.filed,f.accession_number,f.frame,f.source_url,f.retrieved_at)
        for f in selected)
    return tuple(QuarterlyCashFlowFact(q.value,q.unit,q.start,q.end,CAPEX_CONCEPTS[0],
        q.source_urls,q.accession_numbers,q.method) for q in derive_quarterly_cash_flows(mapped))

def derive_free_cash_flow(operating: tuple[QuarterlyCashFlowFact,...],
                          capex: tuple[QuarterlyCashFlowFact,...]) -> tuple[FreeCashFlowQuarter,...]:
    """FCF = operating cash flow minus capex outflow magnitude, aligned by exact quarter."""
    by_period={}
    for item in capex:
        by_period.setdefault((item.start,item.end,item.unit),[]).append(item)
    result=[]
    for op in operating:
        matches=by_period.get((op.start,op.end,op.unit),[])
        if len(matches)!=1: continue
        spend=matches[0]
        if op.unit not in {"USD","EUR","GBP","CAD","AUD","JPY","KRW","CNY","CHF"}:
            continue
        # SEC payments-to-acquire facts are normally positive cash outflows.
        # Negative values are not silently flipped: they are ambiguous without filing review.
        if spend.value < 0: continue
        result.append(FreeCashFlowQuarter(op.value-spend.value,op.unit,op.start,op.end,
            op.value,spend.value,tuple(dict.fromkeys(op.source_urls+spend.source_urls)),
            tuple(dict.fromkeys(op.accession_numbers+spend.accession_numbers)),
            "operating cash flow minus reported positive capex outflow"))
    return tuple(sorted(result,key=lambda x:x.end))

def to_financial_facts(quarters: tuple[QuarterlyCashFlowFact,...], source_name: str = "SEC companyfacts"):
    """Convert normalized quarterly amounts to unverified model facts.

    SEC extraction provenance is retained, but extraction alone is not treated as
    independent verification of accounting interpretation.
    """
    from .models import FinancialFact
    from datetime import date
    result=[]
    for item in quarters:
        if item.unit not in {"USD","EUR","GBP","CAD","AUD","JPY","KRW","CNY","CHF"}:
            continue
        if not item.source_urls:
            continue
        result.append(FinancialFact(
            value=item.value,
            currency=item.unit,
            period_end=item.end,
            source_url=item.source_urls[-1],
            source_name=source_name,
            retrieved_at=date.today(),
            unit="cash_flow",
            verified=False,
        ))
    return tuple(result)

@dataclass(frozen=True)
class FreeCashFlowTrend:
    latest_quarter_end: date
    trailing_twelve_months: Decimal
    prior_trailing_twelve_months: Decimal | None
    unit: str
    direction: str

def summarize_free_cash_flow_trend(quarters: tuple[FreeCashFlowQuarter,...]) -> FreeCashFlowTrend | None:
    """Summarize FCF only across contiguous non-overlapping quarter records."""
    rows=sorted(quarters,key=lambda x:x.end)
    if len(rows)<4:
        return None
    if len({x.unit for x in rows})!=1:
        return None
    if any(left.end>=right.start for left,right in zip(rows,rows[1:])):
        return None
    latest=rows[-4:]
    if any((right.start-left.end).days!=1 for left,right in zip(latest,latest[1:])):
        return None
    current=sum((x.value for x in latest),Decimal("0"))
    previous=None
    direction="INSUFFICIENT_HISTORY"
    if len(rows)>=8:
        prior=rows[-8:-4]
        if all((right.start-left.end).days==1 for left,right in zip(prior,prior[1:])) and (latest[0].start-prior[-1].end).days==1:
            previous=sum((x.value for x in prior),Decimal("0"))
            direction="IMPROVING" if current>previous else "DETERIORATING" if current<previous else "STABLE"
    return FreeCashFlowTrend(latest[-1].end,current,previous,latest[0].unit,direction)
