"""Cross-source financial-fact reconciliation without silent source selection.

Inputs must already be linked to one issuer and one canonical concept. This layer
compares exact period, currency and unit; it does not infer taxonomy equivalence,
rounding tolerances, consolidation scope or accounting correctness.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from urllib.parse import urlsplit

from .models import FinancialFact


@dataclass(frozen=True)
class FinancialFactObservation:
    issuer_id: str
    concept: str
    fact: FinancialFact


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
    """Maximum one-to-one match between source labels and publisher hosts.

    Requiring both dimensions to be distinct prevents duplicate URLs on one host,
    or multiple hosts carrying the same source label, from inflating corroboration.
    """
    hosts_by_source: dict[str, set[str]] = {}
    for row in rows:
        source = row.fact.source_name.strip().casefold()
        host = urlsplit(row.fact.source_url).hostname
        if host:
            hosts_by_source.setdefault(source, set()).add(host.casefold())

    matched_host_to_source: dict[str, str] = {}

    def assign(source: str, visited_hosts: set[str]) -> bool:
        for host in sorted(hosts_by_source.get(source, ())):
            if host in visited_hosts:
                continue
            visited_hosts.add(host)
            previous_source = matched_host_to_source.get(host)
            if previous_source is None or assign(previous_source, visited_hosts):
                matched_host_to_source[host] = source
                return True
        return False

    count = 0
    for source in sorted(hosts_by_source):
        if assign(source, set()):
            count += 1
    return count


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
        for row in observations
    ):
        raise ValueError("financial observations require issuer, concept and typed fact")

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
        "Matching values across sources are corroboration, not proof of accounting correctness"
        if status == "CORROBORATED"
        else "Only one distinct source identity is available; independent corroboration is absent"
    )
    if not verified:
        warning += "; at least one source observation remains unverified"
    return FinancialFactResolution(
        issuer_id, concept, status, period_end, currency, unit, value,
        len(rows), independent_source_count, source_urls, verified, warning,
    )
