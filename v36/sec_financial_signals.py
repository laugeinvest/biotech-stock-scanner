"""Conservative SEC financial signal derivation for the V36 production scan.

Only a four-quarter, contiguous, same-currency TTM free-cash-flow sign is emitted.
It is a single partial input to financial resilience, never a standalone opportunity
or risk conclusion. Missing/ambiguous periods remain unavailable.
"""
from __future__ import annotations

from datetime import date
from typing import Iterable

from .models import EvidenceLevel, EvidenceRef, Signal
from .sec_financial_history import build_sec_financial_history
from .sec_xbrl import SecXbrlFact


def build_sec_financial_signals(
    facts: Iterable[SecXbrlFact], as_of: str
) -> Signal | None:
    """Return one partial FCF-sign signal, or None when SEC evidence is insufficient."""
    parsed = date.fromisoformat(as_of)
    if parsed.isoformat() != as_of:
        raise ValueError("as_of must be a canonical ISO date")
    eligible = tuple(
        fact for fact in facts
        if fact.filed is not None
        and fact.filed <= as_of
        and fact.end <= as_of
    )
    if not eligible:
        return None
    history = build_sec_financial_history(eligible)
    trend = history.free_cash_flow_trend
    if trend is None or trend.latest_quarter_end > parsed:
        return None

    # Preserve a source reference for each of the four quarters used in the TTM.
    evidence_by_key = {}
    for quarter in history.free_cash_flow_quarters[-4:]:
        accession_set = set(quarter.accession_numbers)
        for fact in eligible:
            if (
                fact.accession_number in accession_set
                and fact.source_url in quarter.source_urls
                and fact.retrieved_at.date() <= parsed
            ):
                key = (fact.source_url, fact.accession_number)
                evidence_by_key[key] = EvidenceRef(
                    source="SEC CompanyFacts",
                    url=fact.source_url,
                    retrieved_at=fact.retrieved_at.isoformat(),
                    published_at=fact.filed,
                    document_id=fact.accession_number,
                )
    evidence = tuple(evidence_by_key[key] for key in sorted(evidence_by_key))
    if len(evidence) < 4:
        return None

    amount = trend.trailing_twelve_months
    # The scorer applies direction by inversion for NEGATIVE signals. Keep the
    # magnitude at 100 for either non-zero sign so negative FCF maps to 0,
    # positive FCF maps to 100, and zero remains neutral at 50.
    value = 100.0 if amount != 0 else 50.0
    direction = "POSITIVE" if amount > 0 else "NEGATIVE" if amount < 0 else "NEUTRAL"
    confidence = min(1.0, len(evidence) / 4.0)
    return Signal(
        name="financial_resilience",
        value=value,
        direction=direction,
        evidence_level=EvidenceLevel.PARTIAL,
        confidence=confidence,
        evidence=evidence,
        rationale=(
            f"Sign-only TTM free-cash-flow input: {amount} {trend.unit} "
            f"through {trend.latest_quarter_end.isoformat()}; derived from four "
            "contiguous SEC-reported quarters. This is one partial financial "
            "dimension, not a complete resilience, opportunity, or risk assessment."
        ),
        as_of=as_of,
    )
