"""Typed, auditable contracts for V36. Model output is not a verified fact."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
from decimal import Decimal
from typing import Optional
import hashlib, json
from math import isfinite
from .currencies import is_iso4217_currency

class EvidenceLevel(str, Enum):
    VERIFIED = "VERIFIED"
    PARTIAL = "PARTIAL"
    UNVERIFIED = "UNVERIFIED"
    UNKNOWN = "UNKNOWN"

@dataclass(frozen=True)
class EvidenceRef:
    source: str
    url: str
    retrieved_at: str
    published_at: Optional[str] = None
    document_id: Optional[str] = None
    content_hash: Optional[str] = None
    @classmethod
    def from_bytes(cls, source, url, payload: bytes, published_at=None, document_id=None):
        return cls(source, url, datetime.now(timezone.utc).isoformat(), published_at, document_id, hashlib.sha256(payload).hexdigest())

@dataclass(frozen=True)
class Signal:
    name: str
    value: Optional[float]
    direction: str
    evidence_level: EvidenceLevel
    confidence: float
    evidence: tuple[EvidenceRef, ...] = ()
    rationale: str = ""
    as_of: str = ""
    def __post_init__(self):
        if self.direction not in {"POSITIVE", "NEGATIVE", "NEUTRAL", "UNKNOWN"}: raise ValueError("invalid signal direction")
        if not isfinite(self.confidence) or not 0 <= self.confidence <= 1: raise ValueError("confidence must be finite and in [0,1]")
        if self.value is not None and (not isfinite(self.value) or not 0 <= self.value <= 100):
            raise ValueError("signal value must be finite and in [0,100]")
        if self.evidence_level == EvidenceLevel.UNKNOWN and self.value is not None: raise ValueError("UNKNOWN signal cannot contain a factual value")

@dataclass(frozen=True)
class IntelligenceCard:
    issuer_id: str
    ticker: str
    as_of: str
    opportunity_score: Optional[float]
    risk_score: Optional[float]
    evidence_confidence: Optional[float]
    data_coverage: float
    signals: tuple[Signal, ...] = ()
    warnings: tuple[str, ...] = ()
    methodology_version: str = "v36.0.0"
    def __post_init__(self):
        for score in (self.opportunity_score, self.risk_score):
            if score is not None and (not isfinite(score) or not 0 <= score <= 100): raise ValueError("scores must be finite and in [0,100]")
        if self.evidence_confidence is not None and (
            not isfinite(self.evidence_confidence) or not 0 <= self.evidence_confidence <= 1
        ):
            raise ValueError("evidence confidence must be finite and in [0,1]")
        if not isfinite(self.data_coverage) or not 0 <= self.data_coverage <= 1:
            raise ValueError("data coverage must be finite and in [0,1]")

def stable_signal_id(signal: Signal) -> str:
    raw = json.dumps({"name":signal.name,"value":signal.value,"direction":signal.direction,"level":signal.evidence_level.value,"as_of":signal.as_of,"evidence":[e.content_hash or e.url for e in signal.evidence]}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:24]

@dataclass(frozen=True)
class FinancialFact:
    value: Decimal
    currency: str
    period_end: date
    source_url: str
    source_name: str
    retrieved_at: date
    unit: str = "currency"
    verified: bool = False
    def __post_init__(self):
        if not isinstance(self.value,Decimal):
            raise ValueError("financial fact value must be a Decimal")
        if not isinstance(self.currency,str) or not is_iso4217_currency(self.currency):
            raise ValueError("currency must be a recognized ISO 4217 code")
        if not isinstance(self.period_end,date) or isinstance(self.period_end,datetime):
            raise ValueError("period_end must be a calendar date")
        if not isinstance(self.retrieved_at,date) or isinstance(self.retrieved_at,datetime):
            raise ValueError("retrieved_at must be a calendar date")
        if not isinstance(self.source_url,str) or not self.source_url.startswith("https://") or not isinstance(self.source_name,str) or not self.source_name.strip():
            raise ValueError("HTTPS source URL and source name are required")
        if not isinstance(self.unit,str) or not self.unit.strip():
            raise ValueError("financial fact unit is required")
        if not isinstance(self.verified,bool):
            raise ValueError("financial fact verified flag must be a boolean")
        if not self.value.is_finite():
            raise ValueError("financial fact value must be finite")
        if self.value < 0 and self.unit == "cash":
            raise ValueError("cash cannot be negative")

@dataclass(frozen=True)
class RunwayResult:
    months: Optional[Decimal]
    status: str
    cash_currency: Optional[str]
    reason: str

@dataclass(frozen=True)
class DilutionInstrument:
    instrument_type: str
    quantity: Optional[int]
    strike_price: Optional[Decimal]
    currency: Optional[str]
    expiry: Optional[date]
    source_url: str
    verified: bool = False

    instrument_id: Optional[str] = None
    underlying_security: Optional[str] = None
    exercise_style: Optional[str] = None
    cashless_exercise: Optional[bool] = None
    registered_capacity: Optional[int] = None
    drawn_amount: Optional[int] = None
    capacity_unit: Optional[str] = None
    notes: str = ""
    def __post_init__(self):
        if not self.instrument_type or not self.source_url:
            raise ValueError("instrument type and source URL are required")
        if self.quantity is not None and (not isinstance(self.quantity, int) or isinstance(self.quantity, bool) or self.quantity < 0):
            raise ValueError("quantity must be a non-negative integer")
        if self.strike_price is not None and (not self.strike_price.is_finite() or self.strike_price < 0):
            raise ValueError("strike price must be finite and non-negative")
        if self.strike_price is not None and not self.currency:
            raise ValueError("strike price currency is required when a strike is supplied")
        if self.registered_capacity is not None and (not isinstance(self.registered_capacity, int) or isinstance(self.registered_capacity, bool) or self.registered_capacity < 0):
            raise ValueError("registered capacity must be a non-negative integer")
        if self.drawn_amount is not None and (not isinstance(self.drawn_amount, int) or isinstance(self.drawn_amount, bool) or self.drawn_amount < 0):
            raise ValueError("drawn amount must be a non-negative integer")
        if self.registered_capacity is not None and self.drawn_amount is not None and self.drawn_amount > self.registered_capacity:
            raise ValueError("drawn amount cannot exceed registered capacity")
        if self.cashless_exercise not in {None, True, False}:
            raise ValueError("cashless_exercise must be true, false or unknown")
        if self.expiry is not None and (
            not isinstance(self.expiry, date) or isinstance(self.expiry, datetime)
        ):
            raise ValueError("expiry must be a calendar date or None")
