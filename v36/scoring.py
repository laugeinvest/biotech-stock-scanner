"""Transparent baseline scoring; this is not a trained predictive model."""
from math import isfinite
from .models import Signal, EvidenceLevel, IntelligenceCard


def _evidence_date(value: str, field: str):
    """Parse an evidence timestamp/date without silently accepting malformed provenance."""
    from datetime import date, datetime

    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"scored evidence requires a valid {field} date")
    try:
        if field == "published_at":
            return date.fromisoformat(value[:10])
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except (TypeError, ValueError):
        raise ValueError(f"scored evidence requires a valid {field} date") from None


DEFAULT_WEIGHTS = {"clinical_momentum": 0.25, "financial_resilience": 0.25, "catalyst_quality": 0.20, "commercial_progress": 0.15, "ownership_quality": 0.05, "valuation_context": 0.10}


def build_intelligence_card(issuer_id: str, ticker: str, as_of: str, signals: list[Signal], risk_signals: list[Signal], weights: dict[str, float] | None = None, minimum_coverage: float = 0.60, minimum_confidence: float = 0.60) -> IntelligenceCard:
    """Score only unique, bounded, available dimensions; missing data reduces coverage."""
    weights = DEFAULT_WEIGHTS.copy() if weights is None else dict(weights)
    if not weights or any(not isinstance(w, (int, float)) or isinstance(w, bool) or not isfinite(w) or w < 0 for w in weights.values()) or sum(weights.values()) <= 0:
        raise ValueError("weights must be finite, non-negative numbers with positive total")
    for threshold in (minimum_coverage, minimum_confidence):
        if not isinstance(threshold, (int, float)) or isinstance(threshold, bool) or not isfinite(threshold) or not 0 <= threshold <= 1:
            raise ValueError("coverage and confidence thresholds must be in [0,1]")
    names = [s.name for s in signals]
    if len(names) != len(set(names)):
        raise ValueError("duplicate signal names are ambiguous; supply one reconciled signal per dimension")
    risk_names = [s.name for s in risk_signals]
    if len(risk_names) != len(set(risk_names)):
        raise ValueError("duplicate risk signal names are ambiguous")
    cutoff = __import__("datetime").date.fromisoformat(as_of)
    for signal in (*signals, *risk_signals):
        if signal.as_of != as_of:
            raise ValueError(f"signal date must match intelligence card date: {signal.name}")
        if (
            not isinstance(signal.confidence, (int, float))
            or isinstance(signal.confidence, bool)
            or not isfinite(signal.confidence)
            or not 0 <= signal.confidence <= 1
        ):
            raise ValueError(f"signal confidence must be finite and in [0,1]: {signal.name}")
        if signal.value is not None and (not isfinite(signal.value) or not 0 <= signal.value <= 100):
            raise ValueError(f"signal value must be in [0,100]: {signal.name}")
        if signal.value is not None and signal.evidence_level != EvidenceLevel.UNKNOWN:
            if not signal.evidence or any(
                not isinstance(evidence.url, str) or not evidence.url.startswith("https://")
                for evidence in signal.evidence
            ):
                raise ValueError(
                    f"scored signal requires at least one HTTPS evidence reference: {signal.name}"
                )
            for evidence in signal.evidence:
                if _evidence_date(evidence.retrieved_at, "retrieved_at") > cutoff:
                    raise ValueError(
                        f"scored evidence was retrieved after the as-of date: {signal.name}"
                    )
                if evidence.published_at is not None and _evidence_date(evidence.published_at, "published_at") > cutoff:
                    raise ValueError(
                        f"scored evidence was published after the as-of date: {signal.name}"
                    )
    by_name = {s.name: s for s in signals}
    valid = [
        (name, by_name[name])
        for name in weights
        if name in by_name
        and by_name[name].value is not None
        and by_name[name].evidence_level != EvidenceLevel.UNKNOWN
        and by_name[name].direction != "UNKNOWN"
    ]
    total_weight = sum(weights.values())
    valid_weight = sum(weights[name] for name, _ in valid)
    coverage = valid_weight / total_weight
    # Evidence confidence must use the same dimension weights as coverage and
    # opportunity scoring. An unimportant low-weight signal must not count as
    # much as a core dimension merely because both are present.
    confidence = (
        sum(signal.confidence * weights[name] for name, signal in valid) / valid_weight
        if valid_weight
        else 0.0
    )
    warnings = []
    opportunity = None
    if coverage < minimum_coverage:
        warnings.append("INSUFFICIENT_SIGNAL_COVERAGE")
    elif confidence < minimum_confidence:
        warnings.append("INSUFFICIENT_EVIDENCE_CONFIDENCE")
    else:
        opportunity = sum(
            (100 - signal.value if signal.direction == "NEGATIVE" else signal.value) * weights[name]
            for name, signal in valid
        ) / valid_weight
    known_risks = [
        signal.value for signal in risk_signals
        if signal.value is not None
        and signal.evidence_level != EvidenceLevel.UNKNOWN
        and signal.direction != "UNKNOWN"
        and signal.confidence >= minimum_confidence
    ]
    # A partial subset must not be presented as the issuer's overall risk score.
    # Risk is available only when every supplied risk dimension has validated,
    # sufficiently confident evidence; otherwise preserve UNKNOWN.
    risk_complete = bool(risk_signals) and len(known_risks) == len(risk_signals)
    risk = sum(known_risks) / len(known_risks) if risk_complete else None
    if not risk_complete:
        warnings.append("RISK_DATA_INCOMPLETE")
    return IntelligenceCard(
        issuer_id, ticker, as_of, opportunity, risk, confidence, coverage,
        tuple(signals) + tuple(risk_signals), tuple(warnings)
    )
