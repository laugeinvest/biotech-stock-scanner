"""Conservative debt-position reconciliation from same-date SEC instant facts."""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from .sec_metrics import MetricCandidate

@dataclass(frozen=True)
class DebtPosition:
    total: Decimal | None
    currency: str | None
    as_of: str | None
    method: str
    components: tuple[str,...]
    source_urls: tuple[str,...]
    accession_numbers: tuple[str,...]
    status: str
    warning: str

_PAIRS=(
    ("LongTermDebtCurrent","LongTermDebtNoncurrent","DEBT_ONLY_CURRENT_PLUS_NONCURRENT"),
    ("LongTermDebtAndFinanceLeaseObligationsCurrent",
     "LongTermDebtAndFinanceLeaseObligationsNoncurrent",
     "DEBT_AND_FINANCE_LEASES_CURRENT_PLUS_NONCURRENT"),
)
_TOTALS=("LongTermDebt","LongTermDebtAndFinanceLeaseObligations")

def reconcile_debt_position(candidates: tuple[MetricCandidate,...]) -> DebtPosition:
    rows=[row.fact for row in candidates if row.metric=="debt"]
    if not rows:
        return DebtPosition(None,None,None,"NONE",(),(),(),"UNKNOWN","No eligible debt facts supplied")
    dates={row.end for row in rows}
    if len(dates)!=1:
        return DebtPosition(None,None,None,"NONE",(),(),(),"AMBIGUOUS","Debt facts span multiple reporting dates")
    units={row.unit for row in rows}
    if len(units)!=1:
        return DebtPosition(None,None,next(iter(dates)),"NONE",(),(),(),"INCOMPARABLE","Debt facts use mixed currencies or units")
    if any(row.value<0 for row in rows):
        return DebtPosition(None,next(iter(units)),next(iter(dates)),"NONE",(),(),(),"INVALID","Negative debt fact requires source review")
    concept_values={}
    for row in rows:
        concept_values.setdefault(row.concept,set()).add(row.value)
    conflicts={concept for concept,values in concept_values.items() if len(values)>1}
    if conflicts:
        return DebtPosition(None,next(iter(units)),next(iter(dates)),"NONE",tuple(sorted(conflicts)),
            tuple(dict.fromkeys(item.source_url for item in rows)),
            tuple(dict.fromkeys(item.accession_number for item in rows if item.accession_number)),
            "AMBIGUOUS","Conflicting latest-filed values exist for the same debt concept")
    # Identical observations from multiple filings retain source provenance but count once.
    by_concept={row.concept:row for row in rows}
    complete_pairs=[]
    for current,noncurrent,method in _PAIRS:
        if current in by_concept and noncurrent in by_concept:
            complete_pairs.append((current,noncurrent,method))
    totals=[concept for concept in _TOTALS if concept in by_concept]
    if len(complete_pairs)==1 and not totals:
        current,noncurrent,method=complete_pairs[0]
        parts=(by_concept[current],by_concept[noncurrent])
        return DebtPosition(sum((item.value for item in parts),Decimal("0")),
            next(iter(units)),next(iter(dates)),method,(current,noncurrent),
            tuple(dict.fromkeys(item.source_url for item in parts)),
            tuple(dict.fromkeys(item.accession_number for item in parts if item.accession_number)),
            "RECONCILED","Same-date current and noncurrent components summed; review filing classification")
    if len(totals)==1 and not complete_pairs and len(rows)==1:
        item=by_concept[totals[0]]
        return DebtPosition(item.value,item.unit,item.end,"REPORTED_TOTAL",(item.concept,),
            (item.source_url,),(item.accession_number,) if item.accession_number else (),
            "REPORTED","Single reported total debt candidate; confirm definition and lease inclusion")
    if complete_pairs or totals:
        return DebtPosition(None,next(iter(units)),next(iter(dates)),"NONE",tuple(sorted(by_concept)),
            tuple(dict.fromkeys(item.source_url for item in rows)),
            tuple(dict.fromkeys(item.accession_number for item in rows if item.accession_number)),
            "AMBIGUOUS","Overlapping total and component tags or multiple debt structures; do not aggregate")
    return DebtPosition(None,next(iter(units)),next(iter(dates)),"NONE",tuple(sorted(by_concept)),
        tuple(dict.fromkeys(item.source_url for item in rows)),
        tuple(dict.fromkeys(item.accession_number for item in rows if item.accession_number)),
        "PARTIAL","Current/noncurrent debt components are incomplete; no total inferred")
