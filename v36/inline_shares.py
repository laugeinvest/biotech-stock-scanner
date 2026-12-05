"""Conservative selector for SEC DEI shares-outstanding facts."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from v36.inline_xbrl import InlineXbrlDocument, InlineXbrlFact


@dataclass(frozen=True)
class SelectedSharesOutstanding:
    shares: int
    concept: str
    fact_date: str
    status: str
    warnings: tuple[str, ...]


def select_shares_outstanding(
    document: InlineXbrlDocument,
    filing_date: str,
    *,
    expected_cik: str | None = None,
    max_age_days: int = 120,
) -> SelectedSharesOutstanding:
    """Select the latest eligible DEI shares fact on/before filing date.

    Requires a non-dimensional instant context, a shares unit and optionally
    an exact CIK match. This is basic shares outstanding, not fully diluted
    shares and not a substitute for reconciling later share issuances.
    """
    target = date.fromisoformat(filing_date)
    if max_age_days < 0:
        raise ValueError("max_age_days cannot be negative")
    candidates: list[tuple[date, InlineXbrlFact]] = []
    for fact in document.facts:
        if fact.name != "dei:EntityCommonStockSharesOutstanding":
            continue
        if not fact.is_numeric or not isinstance(fact.value, (int, float)):
            continue
        context = document.contexts.get(fact.context_ref)
        if context is None or context.instant is None or context.dimensions:
            continue
        unit = document.units.get(fact.unit_ref or "", fact.unit_ref or "").strip().lower()
        if unit not in {"xbrli:shares", "shares"}:
            continue
        if expected_cik is not None:
            actual = (context.identifier or "").lstrip("0")
            if actual != str(expected_cik).lstrip("0"):
                continue
        fact_date = date.fromisoformat(context.instant)
        if fact_date > target or (target - fact_date).days > max_age_days:
            continue
        if fact.value <= 0 or int(fact.value) != fact.value:
            continue
        candidates.append((fact_date, fact))
    if not candidates:
        raise LookupError("no eligible DEI shares-outstanding fact within allowed age")
    latest_date = max(item[0] for item in candidates)
    latest = [fact for fact_date, fact in candidates if fact_date == latest_date]
    precision = max(_precision_rank(fact) for fact in latest)
    best = [fact for fact in latest if _precision_rank(fact) == precision]
    values = {int(fact.value) for fact in best}
    if len(values) != 1:
        raise LookupError("ambiguous shares-outstanding facts at latest date/precision")
    warnings = ("BASIC_SHARES_NOT_FULLY_DILUTED",)
    if latest_date != target:
        warnings += ("SHARES_FACT_PRECEDES_FILING_DATE",)
    return SelectedSharesOutstanding(
        shares=values.pop(),
        concept="dei:EntityCommonStockSharesOutstanding",
        fact_date=latest_date.isoformat(),
        status="SELECTED_REQUIRES_CAP_TABLE_RECONCILIATION",
        warnings=warnings,
    )


def _precision_rank(fact: InlineXbrlFact) -> float:
    raw = (fact.decimals or "").upper()
    if raw == "INF":
        return float("inf")
    try:
        return float(raw)
    except (TypeError, ValueError):
        return float("-inf")
