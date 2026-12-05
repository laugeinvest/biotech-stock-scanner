"""Conservative SEC Company Facts extraction for V36.

Only standard SEC companyfacts concepts are considered. Facts are paired by
filing accession and period end; cash-flow durations are not annualized or
derived from year-to-date values. Missing/ambiguous facts remain unavailable.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

SEC_FACTS_BASE = "https://data.sec.gov/api/xbrl/companyfacts/"
SEC_ARCHIVES_BASE = "https://www.sec.gov/Archives/edgar/data/"
ALLOWED_FORMS = {"10-K", "10-Q", "20-F", "40-F"}
CASH_CONCEPTS = (
    "CashAndCashEquivalentsAtCarryingValue",
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
)
OPERATING_CASH_FLOW_CONCEPTS = (
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
)


@dataclass(frozen=True)
class SecFact:
    metric: str
    value: float
    unit: str
    period_start: str | None
    period_end: str
    filing_date: str
    form: str
    accession: str
    concept: str
    source_url: str


@dataclass(frozen=True)
class SecFinancialSnapshot:
    cik: str
    entity_name: str
    currency: str
    cash: SecFact
    operating_cash_flow: SecFact
    period_months: int
    status: str
    warnings: tuple[str, ...] = ()


def _valid_date(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _facts_for(facts: dict[str, Any], concepts: tuple[str, ...], metric: str,
               forms: set[str]) -> list[SecFact]:
    found: list[SecFact] = []
    for taxonomy in ("us-gaap", "ifrs-full"):
        namespace = facts.get(taxonomy, {})
        if not isinstance(namespace, dict):
            continue
        for concept in concepts:
            block = namespace.get(concept)
            if not isinstance(block, dict):
                continue
            units = block.get("units", {})
            if not isinstance(units, dict):
                continue
            for unit, entries in units.items():
                if not isinstance(entries, list):
                    continue
                for item in entries:
                    if not isinstance(item, dict):
                        continue
                    form = item.get("form")
                    accession = item.get("accn")
                    filed, end, value = item.get("filed"), item.get("end"), item.get("val")
                    if form not in forms or not accession or not _valid_date(filed) or not _valid_date(end):
                        continue
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        continue
                    start = item.get("start")
                    if start is not None and not _valid_date(start):
                        continue
                    cik = str(facts.get("_cik", "")).zfill(10)
                    url = f"{SEC_FACTS_BASE}CIK{cik}.json"
                    found.append(SecFact(
                        metric=metric, value=float(value), unit=str(unit),
                        period_start=start, period_end=end, filing_date=filed,
                        form=form, accession=str(accession), concept=concept,
                        source_url=url,
                    ))
    return found


def _duration_months(fact: SecFact) -> int | None:
    if not fact.period_start:
        return None
    days = (date.fromisoformat(fact.period_end) - date.fromisoformat(fact.period_start)).days
    if 70 <= days <= 110:
        return 3
    if 330 <= days <= 400:
        return 12
    return None


def extract_financial_snapshot(companyfacts: dict[str, Any], *,
                               allowed_forms: set[str] | None = None) -> SecFinancialSnapshot:
    """Extract latest same-filing USD cash and operating cash flow snapshot.

    Deliberately rejects unsupported YTD durations and mixed filing contexts.
    The returned runway input is not a forecast and should be treated as a
    historical screening metric only.
    """
    if not isinstance(companyfacts, dict) or not isinstance(companyfacts.get("facts"), dict):
        raise ValueError("invalid SEC companyfacts payload")
    cik = str(companyfacts.get("cik") or "").strip()
    if not cik.isdigit():
        raise ValueError("SEC companyfacts payload requires numeric CIK")
    forms = allowed_forms or ALLOWED_FORMS
    facts = companyfacts["facts"]
    facts = dict(facts)
    facts["_cik"] = cik

    cash_facts = _facts_for(facts, CASH_CONCEPTS, "cash", forms)
    flow_facts = _facts_for(facts, OPERATING_CASH_FLOW_CONCEPTS, "operating_cash_flow", forms)
    candidates = []
    for cash in cash_facts:
        if cash.unit != "USD" or cash.period_start is not None:
            continue
        for flow in flow_facts:
            months = _duration_months(flow)
            if (flow.unit != "USD" or months is None or
                flow.accession != cash.accession or
                flow.period_end != cash.period_end or
                flow.filing_date != cash.filing_date or
                flow.form != cash.form):
                continue
            candidates.append((cash, flow, months))
    if not candidates:
        raise LookupError("no compatible same-filing USD cash and operating cash-flow facts")

    # Prefer the most recently filed compatible report; if duplicate standard
    # concepts exist for the same context, keep the first candidate deterministically.
    candidates.sort(key=lambda row: (row[0].filing_date, row[0].period_end, row[2]), reverse=True)
    cash, flow, months = candidates[0]
    return SecFinancialSnapshot(
        cik=cik.zfill(10),
        entity_name=str(companyfacts.get("entityName") or ""),
        currency="USD",
        cash=cash,
        operating_cash_flow=flow,
        period_months=months,
        status="EXTRACTED_REQUIRES_VALIDATION",
        warnings=("HISTORICAL_REPORTED_FACTS_NOT_A_FORECAST",
                  "ONLY_STANDARD_TAXONOMY_FACTS_AND_MATCHED_FILING_CONTEXT_USED"),
    )



def assess_snapshot_freshness(snapshot: SecFinancialSnapshot,
                              submissions: dict[str, Any]) -> dict[str, Any]:
    """Compare extracted facts with the latest 10-Q/10-K in SEC submissions.

    This detects a dangerous case where older standard-taxonomy facts are
    returned even though a newer periodic filing exists but uses unsupported
    concepts or contexts. It does not claim that a newer filing contains
    extractable cash-flow data.
    """
    if not isinstance(submissions, dict):
        raise ValueError("invalid SEC submissions payload")
    recent = submissions.get("filings", {}).get("recent", {})
    if not isinstance(recent, dict):
        return {"status": "UNKNOWN", "latest_periodic_filing_date": None}
    forms = recent.get("form", [])
    filed_dates = recent.get("filingDate", [])
    accessions = recent.get("accessionNumber", [])
    report_dates = recent.get("reportDate", [])
    documents = []
    for index, form in enumerate(forms):
        if form not in {"10-Q", "10-K", "20-F", "40-F"}:
            continue
        filed = filed_dates[index] if index < len(filed_dates) else None
        if not _valid_date(filed):
            continue
        documents.append({
            "form": form,
            "filing_date": filed,
            "accession": accessions[index] if index < len(accessions) else None,
            "report_date": report_dates[index] if index < len(report_dates) else None,
        })
    if not documents:
        return {"status": "UNKNOWN", "latest_periodic_filing_date": None}
    latest = max(documents, key=lambda item: (item["filing_date"], item["form"]))
    stale = snapshot.cash.filing_date < latest["filing_date"]
    return {
        "status": "STALE_SUPPORTED_FACTS" if stale else "LATEST_PERIODIC_FILING",
        "latest_periodic_filing_date": latest["filing_date"],
        "latest_periodic_form": latest["form"],
        "latest_periodic_accession": latest["accession"],
        "latest_periodic_report_date": latest["report_date"],
        "extracted_filing_date": snapshot.cash.filing_date,
        "extracted_period_end": snapshot.cash.period_end,
    }
