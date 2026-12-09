"""Core data contracts for V35. Missing data is UNKNOWN, never silently zero."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Any
import hashlib, json

class EvidenceStatus(str, Enum):
    VERIFIED = "VERIFIED"
    PARTIAL = "PARTIAL"
    UNVERIFIED = "UNVERIFIED"
    UNKNOWN = "UNKNOWN"

@dataclass(frozen=True)
class SourceEvidence:
    source_name: str
    source_url: str
    retrieved_at: str
    published_at: str | None = None
    accession: str | None = None
    document_type: str | None = None
    excerpt: str | None = None
    content_sha256: str | None = None

    @classmethod
    def from_content(cls, source_name: str, source_url: str, content: bytes, **kwargs: Any):
        return cls(source_name, source_url, datetime.now(timezone.utc).isoformat(),
                   content_sha256=hashlib.sha256(content).hexdigest(), **kwargs)

@dataclass(frozen=True)
class Issuer:
    issuer_id: str
    legal_name: str
    country_code: str | None = None
    lei: str | None = None
    cik: str | None = None
    primary_exchange: str | None = None
    primary_ticker: str | None = None
    website: str | None = None

@dataclass(frozen=True)
class Listing:
    issuer_id: str
    ticker: str
    exchange_mic: str | None
    country_code: str | None
    currency: str | None = None
    share_class: str | None = None
    listing_type: str = "COMMON_EQUITY"
    is_primary: bool = False

@dataclass(frozen=True)
class FinancialFact:
    issuer_id: str
    metric: str
    value: float | None
    currency: str | None
    unit: str | None
    period_start: str | None
    period_end: str | None
    filing_date: str | None
    status: EvidenceStatus
    evidence: SourceEvidence
    extraction_method: str
    original_value: str | None = None

    def comparable_with(self, other: "FinancialFact") -> bool:
        return bool(self.value is not None and other.value is not None and
                    self.currency == other.currency and self.unit == other.unit and
                    self.period_start == other.period_start and self.period_end == other.period_end)

@dataclass(frozen=True)
class ClinicalTrial:
    registry_id: str
    title: str
    status: str | None
    phase: str | None
    lead_sponsor: str | None
    conditions: tuple[str, ...]
    interventions: tuple[str, ...]
    start_date: str | None
    primary_completion_date: str | None
    evidence: SourceEvidence
    sponsor_match_status: EvidenceStatus = EvidenceStatus.UNKNOWN

@dataclass(frozen=True)
class DilutionInstrument:
    issuer_id: str
    instrument_type: str
    amount: float | None
    currency: str | None
    shares: float | None
    strike_price: float | None
    expiry_date: str | None
    capacity: float | None
    drawn_amount: float | None
    status: EvidenceStatus
    evidence: SourceEvidence
    reconciliation_note: str | None = None

@dataclass(frozen=True)
class FieldAssessment:
    value: Any
    status: EvidenceStatus
    confidence: float
    evidence_ids: tuple[str, ...] = ()
    reason: str | None = None

    def __post_init__(self):
        if not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")
        if self.status == EvidenceStatus.UNKNOWN and self.value is not None:
            raise ValueError("UNKNOWN fields cannot carry a factual value")

@dataclass(frozen=True)
class ScoreCard:
    opportunity_score: float | None
    financial_risk_score: float | None
    evidence_confidence: float
    data_coverage: float
    hard_warnings: tuple[str, ...] = ()

    def __post_init__(self):
        for v in (self.opportunity_score, self.financial_risk_score):
            if v is not None and not 0 <= v <= 100:
                raise ValueError("scores must be in [0,100]")
        if not 0 <= self.evidence_confidence <= 1 or not 0 <= self.data_coverage <= 1:
            raise ValueError("confidence and coverage must be in [0,1]")

def stable_issuer_id(country_code: str, legal_name: str, lei: str | None = None, cik: str | None = None) -> str:
    """Prefer global/legal identifiers; name hash is a last-resort provisional key."""
    if lei: return "LEI:" + lei.upper().replace(" ", "")
    if cik: return "CIK:" + str(cik).zfill(10)
    normalized = " ".join(legal_name.casefold().split())
    digest = hashlib.sha256((country_code.upper() + "|" + normalized).encode()).hexdigest()[:20]
    return "PROVISIONAL:" + digest

def conservative_score(opportunity_components: dict[str, float | None],
                       risk_components: dict[str, float | None],
                       evidence_confidence: float, data_coverage: float) -> ScoreCard:
    """Score only available components; withhold score when coverage is too thin."""
    def mean_known(values):
        known = [float(v) for v in values.values() if v is not None]
        return sum(known) / len(known) if known else None
    opp, risk = mean_known(opportunity_components), mean_known(risk_components)
    warnings = []
    if data_coverage < 0.50:
        opp = None
        warnings.append("INSUFFICIENT_DATA_COVERAGE")
    if evidence_confidence < 0.50:
        opp = None
        warnings.append("INSUFFICIENT_EVIDENCE_CONFIDENCE")
    return ScoreCard(opp, risk, evidence_confidence, data_coverage, tuple(warnings))

def evidence_id(evidence: SourceEvidence) -> str:
    payload = json.dumps(asdict(evidence), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()[:24]
