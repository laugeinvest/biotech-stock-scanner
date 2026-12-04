"""Transparent baseline scoring; this is not a trained predictive model."""
from statistics import mean
from .models import Signal, EvidenceLevel, IntelligenceCard

DEFAULT_WEIGHTS = {"clinical_momentum":0.25,"financial_resilience":0.25,"catalyst_quality":0.20,"commercial_progress":0.15,"ownership_quality":0.05,"valuation_context":0.10}

def build_intelligence_card(issuer_id: str, ticker: str, as_of: str, signals: list[Signal], risk_signals: list[Signal], weights: dict[str,float] | None = None, minimum_coverage: float = 0.60, minimum_confidence: float = 0.60) -> IntelligenceCard:
    """Score only available dimensions; missing dimensions reduce coverage, never become zero."""
    weights = weights or DEFAULT_WEIGHTS
    if any(w < 0 for w in weights.values()) or sum(weights.values()) <= 0: raise ValueError("weights must be non-negative with positive total")
    by_name = {s.name:s for s in signals}
    valid = [(name,by_name[name]) for name in weights if name in by_name and by_name[name].value is not None and by_name[name].evidence_level != EvidenceLevel.UNKNOWN]
    coverage = sum(weights[n] for n,_ in valid) / sum(weights.values())
    confidence = mean([s.confidence for _,s in valid]) if valid else 0.0
    warnings=[]; opportunity=None
    if coverage < minimum_coverage: warnings.append("INSUFFICIENT_SIGNAL_COVERAGE")
    elif confidence < minimum_confidence: warnings.append("INSUFFICIENT_EVIDENCE_CONFIDENCE")
    else:
        denom=sum(weights[n] for n,_ in valid)
        opportunity=sum((s.value if s.direction != "NEGATIVE" else 100-s.value)*weights[n] for n,s in valid)/denom
    known_risks=[s.value for s in risk_signals if s.value is not None and s.evidence_level != EvidenceLevel.UNKNOWN]
    risk=mean(known_risks) if known_risks else None
    if not risk_signals or len(known_risks)<len(risk_signals): warnings.append("RISK_DATA_INCOMPLETE")
    return IntelligenceCard(issuer_id,ticker,as_of,opportunity,risk,confidence,coverage,tuple(signals),tuple(warnings))
