"""Conservative IFRS/ESEF metric candidates with explicit context-period parsing.

Only a narrow allow-list of standard IFRS concepts is recognized. Extension concepts,
unknown units, missing contexts and ambiguous duplicates remain review items.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from xml.etree import ElementTree as ET
from .esef import EsefDocument,EsefFact

# Local names are matched only against standard IFRS taxonomy concepts.
_METRICS={
    "cash": {
        "CashAndCashEquivalents",
        "CashAndCashEquivalentsIncludingDisposalGroups",
    },
    "operating_cash_flow": {
        "CashFlowsFromUsedInOperatingActivities",
    },
    "capex": {
        "PaymentsToAcquirePropertyPlantAndEquipment",
    },
}

@dataclass(frozen=True)
class EsefPeriod:
    context_ref: str
    start: date | None
    end: date
    instant: bool
    has_dimensions: bool = False

@dataclass(frozen=True)
class EsefMetricCandidate:
    metric: str
    concept: str
    value: Decimal
    unit: str | None
    period: EsefPeriod
    source_url: str
    retrieved_at: object
    decimals: str | None
    warning: str

def _local_name(tag: str) -> str:
    return tag.rsplit("}",1)[-1]

def parse_esef_context_period(context_ref: str, xml_text: str) -> EsefPeriod:
    if not isinstance(xml_text,str) or not xml_text.strip():
        raise ValueError("ESEF context XML is missing")
    upper=xml_text.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("ESEF context XML declarations are not accepted")
    try:
        root=ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError("Malformed ESEF context XML") from exc
    period_nodes=[node for node in root.iter() if _local_name(node.tag)=="period"]
    if len(period_nodes)!=1:
        raise ValueError("ESEF context must contain exactly one period")
    children={_local_name(child.tag):(child.text or "").strip() for child in list(period_nodes[0])}
    try:
        if "instant" in children:
            if "startDate" in children or "endDate" in children:
                raise ValueError("ESEF context mixes instant and duration dates")
            instant=date.fromisoformat(children["instant"])
            dimensions=any(_local_name(node.tag) in {"explicitMember","typedMember"} for node in root.iter())
            return EsefPeriod(context_ref,None,instant,True,dimensions)
        start=date.fromisoformat(children["startDate"])
        end=date.fromisoformat(children["endDate"])
    except (KeyError,ValueError) as exc:
        raise ValueError("ESEF context has invalid or incomplete period dates") from exc
    if end<start:
        raise ValueError("ESEF context end precedes start")
    dimensions=any(_local_name(node.tag) in {"explicitMember","typedMember"} for node in root.iter())
    return EsefPeriod(context_ref,start,end,False,dimensions)

def _concept_local_name(concept: str) -> str:
    # Preserve taxonomy prefix in source; only match exact local standard concept.
    return concept.rsplit("#",1)[-1].rsplit(":",1)[-1]

def select_esef_metric_candidates(document: EsefDocument,metric: str) -> tuple[EsefMetricCandidate,...]:
    if metric not in _METRICS:
        raise ValueError(f"Unsupported ESEF metric: {metric}")
    rows=[]
    for fact in document.facts:
        if fact.numeric_value is None or _concept_local_name(fact.concept) not in _METRICS[metric]:
            continue
        if not fact.context_ref or not fact.context_xml:
            continue
        try:
            period=parse_esef_context_period(fact.context_ref,fact.context_xml)
        except ValueError:
            continue
        if period.has_dimensions:
            continue
        if metric=="cash" and not period.instant:
            continue
        if metric in {"operating_cash_flow","capex"} and period.instant:
            continue
        value=fact.numeric_value
        if fact.sign=="-" and value>0:
            value=-value
        if fact.scale is not None:
            value=value*(Decimal(10)**fact.scale)
        unit=fact.unit_definition
        warning=("ESEF candidate only: verify taxonomy namespace, unit, dimensions, "
                 "consolidation scope and filing context before financial use")
        rows.append(EsefMetricCandidate(metric,fact.concept,value,unit,period,
            fact.source_url,fact.retrieved_at,fact.decimals,warning))
    return tuple(sorted(rows,key=lambda row:(row.period.end,row.concept,row.period.context_ref),reverse=True))
