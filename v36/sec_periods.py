"""Period-aware derivation of quarterly operating cash flow from SEC XBRL facts.

Only comparable duration facts with the same concept, taxonomy, unit and fiscal
period start are differenced. Ambiguous or unsupported periods are omitted.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from .sec_xbrl import SecXbrlFact

@dataclass(frozen=True)
class QuarterlyCashFlowFact:
    value: Decimal
    unit: str
    start: date
    end: date
    concept: str
    source_urls: tuple[str, ...]
    accession_numbers: tuple[str, ...]
    method: str

def _date(value: str) -> date:
    return date.fromisoformat(value)

def derive_quarterly_cash_flows(facts: tuple[SecXbrlFact, ...]) -> tuple[QuarterlyCashFlowFact, ...]:
    """Convert discrete quarters and compatible YTD pairs to quarterly amounts.

    This deliberately does not convert currencies, mix concepts, or guess fiscal
    year starts. It requires exact matching start dates for cumulative values.
    """
    eligible=[]
    for fact in facts:
        if fact.taxonomy != "us-gaap" or fact.concept != "NetCashProvidedByUsedInOperatingActivities":
            continue
        if not fact.start or not fact.end:
            continue
        try:
            start,end=_date(fact.start),_date(fact.end)
        except (TypeError,ValueError):
            continue
        days=(end-start).days+1
        if days <= 0 or days > 380:
            continue
        eligible.append((fact,start,end,days))

    groups={}
    for item in eligible:
        fact,start,end,days=item
        groups.setdefault((fact.taxonomy,fact.concept,fact.unit,start),[]).append(item)

    output=[]
    for (_taxonomy,concept,unit,start),rows in groups.items():
        rows.sort(key=lambda item:(item[2],item[0].filed or "",item[0].accession_number or ""))
        for index,(fact,period_start,period_end,days) in enumerate(rows):
            if 70 <= days <= 110:
                output.append(QuarterlyCashFlowFact(fact.value,unit,period_start,period_end,concept,
                    (fact.source_url,),tuple(x for x in (fact.accession_number,) if x),"reported discrete quarter"))
                continue
            if days < 140:
                continue
            prior_candidates=[row for row in rows[:index] if 70 <= (period_end-row[2]).days <= 110]
            if len(prior_candidates)!=1:
                continue
            prior=prior_candidates[0][0]
            # Both facts must represent cumulative periods with the same exact start.
            if prior.start != fact.start:
                continue
            quarter_start=_date(prior.end) + timedelta(days=1)
            output.append(QuarterlyCashFlowFact(fact.value-prior.value,unit,quarter_start,period_end,concept,
                tuple(dict.fromkeys((prior.source_url,fact.source_url))),
                tuple(dict.fromkeys(x for x in (prior.accession_number,fact.accession_number) if x)),
                "derived by subtracting prior same-start cumulative SEC fact"))

    # Remove duplicate period records rather than selecting one silently.
    unique={}
    ambiguous=set()
    for item in output:
        key=(item.concept,item.unit,item.start,item.end)
        if key in unique and unique[key] != item:
            ambiguous.add(key)
        else:
            unique[key]=item
    return tuple(sorted((value for key,value in unique.items() if key not in ambiguous),
                        key=lambda item:(item.end,item.start)))
