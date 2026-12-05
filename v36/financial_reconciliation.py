"""Cross-source financial-fact reconciliation without silent source selection.

Inputs must already be linked to one issuer and one canonical concept. This layer
compares exact period, currency and unit; it does not infer taxonomy equivalence,
rounding tolerances, consolidation scope or accounting correctness.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .models import FinancialFact


@dataclass(frozen=True)
class FinancialFactObservation:
    issuer_id: str
    concept: str
    fact: FinancialFact
    independence_group: str | None = None


@dataclass(frozen=True)
class FinancialFactResolution:
    issuer_id: str
    concept: str
    status: str
    period_end: date | None
    currency: str | None
    unit: str | None
    value: Decimal | None
    observation_count: int
    independent_source_count: int
    source_urls: tuple[str, ...]
    all_observations_verified: bool
    warning: str


def _independent_source_count(rows: tuple[FinancialFactObservation, ...]) -> int:
    """Count only explicitly attested independent-source groups.

    Different URLs, hostnames or display labels do not prove independence: an
    issuer filing mirrored by a regulator or news service can be the same evidence.
    Adapters/callers must supply a stable independence_group only when provenance
    establishes that the underlying evidence is genuinely independent.
    """
    return len({
        row.independence_group.strip().casefold()
        for row in rows
        if isinstance(row.independence_group, str) and row.independence_group.strip()
    })


def reconcile_financial_facts(
    observations: tuple[FinancialFactObservation, ...],
    issuer_id: str,
    concept: str,
) -> FinancialFactResolution:
    """Compare observations for an issuer/concept; never pick a conflicting value."""
    if not isinstance(issuer_id, str) or not issuer_id.strip():
        raise ValueError("issuer ID is required")
    if not isinstance(concept, str) or not concept.strip():
        raise ValueError("canonical concept is required")
    if not isinstance(observations, (tuple, list)):
        raise TypeError("financial observations must be a tuple or list")
    if any(not isinstance(row, FinancialFactObservation) for row in observations):
        raise TypeError("every observation must be a FinancialFactObservation")
    if any(
        not isinstance(row.issuer_id, str) or not row.issuer_id.strip()
        or not isinstance(row.concept, str) or not row.concept.strip()
        or not isinstance(row.fact, FinancialFact)
        or (row.independence_group is not None
            and (not isinstance(row.independence_group, str)
                 or not row.independence_group.strip()))
        for row in observations
    ):
        raise ValueError("financial observations require issuer, concept and typed fact; independence groups must be non-empty when supplied")

    rows = tuple(
        row for row in observations
        if row.issuer_id == issuer_id and row.concept == concept
    )
    if not rows:
        return FinancialFactResolution(
            issuer_id, concept, "MISSING", None, None, None, None, 0, 0, (),
            False, "No financial observations were supplied for this issuer and concept",
        )

    periods = {row.fact.period_end for row in rows}
    currencies = {row.fact.currency for row in rows}
    units = {row.fact.unit for row in rows}
    source_urls = tuple(sorted({row.fact.source_url for row in rows}))
    independent_source_count = _independent_source_count(rows)
    verified = all(row.fact.verified for row in rows)

    if len(periods) != 1:
        return FinancialFactResolution(
            issuer_id, concept, "MULTIPLE_PERIODS", None, None, None, None,
            len(rows), independent_source_count, source_urls, verified,
            "Observations cover different period-end dates; reconcile each period separately",
        )
    period_end = next(iter(periods))
    if len(currencies) != 1 or len(units) != 1:
        return FinancialFactResolution(
            issuer_id, concept, "INCOMPARABLE", period_end, None, None, None,
            len(rows), independent_source_count, source_urls, verified,
            "Observations use different currencies or units; no implicit conversion is allowed",
        )

    values = {row.fact.value for row in rows}
    currency = next(iter(currencies))
    unit = next(iter(units))
    if len(values) != 1:
        return FinancialFactResolution(
            issuer_id, concept, "CONFLICTING_VALUES", period_end, currency, unit, None,
            len(rows), independent_source_count, source_urls, verified,
            "Sources disagree on the exact value; preserve all observations for review",
        )

    value = next(iter(values))
    status = "CORROBORATED" if independent_source_count > 1 else "SINGLE_SOURCE"
    warning = (
        "Matching values across explicitly independent evidence groups are corroboration, not proof of accounting correctness"
        if status == "CORROBORATED"
        else "Independent source provenance has not been established; matching URLs or publisher labels alone are insufficient"
    )
    if not verified:
        warning += "; at least one source observation remains unverified"
    return FinancialFactResolution(
        issuer_id, concept, status, period_end, currency, unit, value,
        len(rows), independent_source_count, source_urls, verified, warning,
    )
