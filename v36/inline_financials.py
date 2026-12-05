"""Conservative selection of cash and operating-cash-flow facts from Inline XBRL.

Only standard, non-dimensional, correctly dated USD facts are eligible.
Restricted cash is reported separately and never added to available cash.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from v36.inline_xbrl import InlineXbrlDocument, InlineXbrlFact


@dataclass(frozen=True)
class SelectedFinancialFacts:
    cash_value: float
    cash_concept: str
    cash_currency: str
    restricted_cash_value: float | None
    operating_cash_flow_value: float
    operating_cash_flow_concept: str
    operating_period_months: int
    estimated_runway_months: float | None
    runway_status: str
    status: str
    warnings: tuple[str, ...]


_CASH_PRIORITY = (
    "us-gaap:CashAndCashEquivalentsAtCarryingValue",
    "us-gaap:Cash",
    "us-gaap:CashEquivalentsAtCarryingValue",
)
_RESTRICTED_CONCEPTS = {
    "us-gaap:RestrictedCashCurrent",
    "us-gaap:RestrictedCashNoncurrent",
}
_OCF_CONCEPTS = {
    "us-gaap:NetCashProvidedByUsedInOperatingActivities",
    "us-gaap:NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
}


def _currency(document: InlineXbrlDocument, fact: InlineXbrlFact) -> str | None:
    raw = document.units.get(fact.unit_ref or "", fact.unit_ref or "")
    token = raw.strip().upper().replace("ISO4217:", "").replace("U_", "")
    if token in {"USD", "US DOLLAR"}:
        return "USD"
    return token or None


def _context_is_consolidated(document: InlineXbrlDocument, fact: InlineXbrlFact):
    context = document.contexts.get(fact.context_ref)
    return context is not None and not context.dimensions, context


def _precision_rank(fact: InlineXbrlFact) -> float:
    raw = (fact.decimals or "").upper()
    if raw == "INF":
        return float("inf")
    try:
        return float(raw)
    except (TypeError, ValueError):
        return float("-inf")


def _select_unique(candidates: list[InlineXbrlFact], label: str):
    if not candidates:
        raise LookupError(f"no eligible {label} fact")
    # SEC filings can repeat the same concept/context in a narrative with
    # coarser rounding and in a table with greater precision. Prefer the
    # most precise reported fact, but never break a precision tie by guessing.
    best_precision = max(_precision_rank(fact) for fact in candidates)
    best = [fact for fact in candidates if _precision_rank(fact) == best_precision]
    values = {(fact.value, fact.unit_ref, fact.context_ref) for fact in best}
    if len(values) != 1:
        details = [(fact.name, fact.value, fact.unit_ref, fact.context_ref, fact.decimals, fact.scale, fact.format) for fact in best]
        raise LookupError(f"ambiguous {label} facts at best precision: {details}")
    return best[0]


def select_cash_and_operating_flow(
    document: InlineXbrlDocument, report_date: str
) -> SelectedFinancialFacts:
    """Selects cash at report_date and YTD operating cash flow ending there.

    The caller must independently verify issuer identity and filing accession.
    """
    target = date.fromisoformat(report_date)
    warnings: list[str] = []
    eligible_cash: dict[str, list[InlineXbrlFact]] = {name: [] for name in _CASH_PRIORITY}
    restricted: list[InlineXbrlFact] = []
    eligible_ocf: list[InlineXbrlFact] = []

    for fact in document.facts:
        if not fact.is_numeric or not isinstance(fact.value, (int, float)):
            continue
        consolidated, context = _context_is_consolidated(document, fact)
        if not consolidated or context is None:
            continue
        if _currency(document, fact) != "USD":
            continue
        if fact.name in eligible_cash and context.instant == report_date:
            eligible_cash[fact.name].append(fact)
        elif fact.name in _RESTRICTED_CONCEPTS and context.instant == report_date:
            restricted.append(fact)
        elif fact.name in _OCF_CONCEPTS and context.end_date == report_date and context.start_date:
            start = date.fromisoformat(context.start_date)
            months = (target.year - start.year) * 12 + target.month - start.month + 1
            if months in {3, 6, 9, 12}:
                eligible_ocf.append(fact)

    cash_fact = None
    for concept in _CASH_PRIORITY:
        if eligible_cash[concept]:
            cash_fact = _select_unique(eligible_cash[concept], "cash")
            break
    if cash_fact is None:
        raise LookupError("no eligible unrestricted cash fact for report date")

    ocf_fact = _select_unique(eligible_ocf, "operating cash flow")
    ocf_context = document.contexts[ocf_fact.context_ref]
    start = date.fromisoformat(ocf_context.start_date)
    months = (target.year - start.year) * 12 + target.month - start.month + 1

    restricted_value = None
    if restricted:
        # Multiple current/noncurrent components are distinct categories.
        # Within each concept/context, prefer the most precise reported fact.
        by_concept = {}
        for fact in restricted:
            by_concept.setdefault(fact.name, []).append(fact)
        try:
            selected_restricted = [
                _select_unique(items, f"restricted cash {concept}")
                for concept, items in by_concept.items()
            ]
            restricted_value = sum(float(fact.value) for fact in selected_restricted)
        except LookupError:
            warnings.append("RESTRICTED_CASH_AMBIGUOUS_NOT_AGGREGATED")

    monthly_burn = (-float(ocf_fact.value) / months) if float(ocf_fact.value) < 0 else 0.0
    if monthly_burn > 0:
        runway_months = float(cash_fact.value) / monthly_burn
        runway_status = "HISTORICAL_RUN_RATE_ESTIMATE_NOT_FORECAST"
        warnings.append("RUNWAY_USES_REPORTED_PERIOD_AVERAGE_BURN")
    else:
        runway_months = None
        runway_status = "NOT_CALCULATED_NONNEGATIVE_OPERATING_CASH_FLOW"

    return SelectedFinancialFacts(
        cash_value=float(cash_fact.value),
        cash_concept=cash_fact.name,
        cash_currency="USD",
        restricted_cash_value=restricted_value,
        operating_cash_flow_value=float(ocf_fact.value),
        operating_cash_flow_concept=ocf_fact.name,
        operating_period_months=months,
        estimated_runway_months=runway_months,
        runway_status=runway_status,
        status="SELECTED_REQUIRES_FILING_LEVEL_VALIDATION",
        warnings=tuple(warnings),
    )
