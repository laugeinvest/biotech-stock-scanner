"""Evidence-preserving FX conversion for cross-market financial comparisons.

Conversion is deliberately a separate result object: the source FinancialFact is
never overwritten and the converted value is never promoted to verified accounting data.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from .currencies import is_iso4217_currency
from .models import FinancialFact


@dataclass(frozen=True)
class FxRate:
    base_currency: str
    quote_currency: str
    rate: Decimal
    effective_date: date
    source_name: str
    source_url: str
    retrieved_at: date
    verified: bool = False

    def __post_init__(self):
        if not is_iso4217_currency(self.base_currency) or not is_iso4217_currency(self.quote_currency):
            raise ValueError("FX currencies must be recognized ISO 4217 codes")
        if self.base_currency == self.quote_currency:
            raise ValueError("FX base and quote currencies must differ")
        if not isinstance(self.rate,Decimal) or not self.rate.is_finite() or self.rate <= 0:
            raise ValueError("FX rate must be a finite positive Decimal")
        if not isinstance(self.source_name,str) or not self.source_name.strip():
            raise ValueError("FX source name is required")
        if not isinstance(self.source_url,str) or not self.source_url.startswith("https://"):
            raise ValueError("FX source URL must use HTTPS")
        if (not isinstance(self.effective_date,date) or isinstance(self.effective_date,datetime)
                or not isinstance(self.retrieved_at,date) or isinstance(self.retrieved_at,datetime)):
            raise ValueError("FX effective and retrieval dates must be calendar dates")
        if self.retrieved_at < self.effective_date:
            raise ValueError("FX retrieval date cannot precede its effective date")
        if not isinstance(self.verified,bool):
            raise ValueError("FX verified flag must be a boolean")


@dataclass(frozen=True)
class FxConversion:
    original_fact: FinancialFact
    converted_value: Decimal | None
    reporting_currency: str
    fx_rate: FxRate | None
    status: str
    reason: str


def convert_financial_fact(fact: FinancialFact, rate: FxRate | None,
                           reporting_currency: str) -> FxConversion:
    """Convert only on an exact period-end FX date; retain both source records."""
    if not is_iso4217_currency(reporting_currency):
        raise ValueError("reporting currency must be a recognized ISO 4217 code")
    if fact.currency == reporting_currency:
        return FxConversion(fact,fact.value,reporting_currency,None,"UNCHANGED",
            "Source fact already uses the requested reporting currency")
    if rate is None:
        return FxConversion(fact,None,reporting_currency,None,"MISSING_RATE",
            "No dated FX evidence supplied; conversion was not attempted")
    if rate.base_currency != fact.currency or rate.quote_currency != reporting_currency:
        return FxConversion(fact,None,reporting_currency,rate,"INCOMPARABLE",
            "FX pair direction does not match source and reporting currencies")
    if rate.effective_date != fact.period_end:
        return FxConversion(fact,None,reporting_currency,rate,"DATE_MISMATCH",
            "FX effective date must exactly match the financial fact period end")
    if not rate.verified:
        return FxConversion(fact,None,reporting_currency,rate,"UNVERIFIED_RATE",
            "FX evidence is not verified; no converted value is emitted")
    value=(fact.value*rate.rate)
    return FxConversion(fact,value,reporting_currency,rate,"CONVERTED_UNVERIFIED",
        "Converted using dated FX evidence; original financial fact remains unchanged and accounting verification is still required")


def convert_financial_facts(facts: tuple[FinancialFact,...], rates: tuple[FxRate,...],
                            reporting_currency: str) -> tuple[FxConversion,...]:
    """Convert a batch without guessing among duplicate dated FX observations."""
    if not is_iso4217_currency(reporting_currency):
        raise ValueError("reporting currency must be a recognized ISO 4217 code")
    results=[]
    for fact in facts:
        if fact.currency==reporting_currency:
            results.append(convert_financial_fact(fact,None,reporting_currency))
            continue
        candidates=[rate for rate in rates
            if rate.base_currency==fact.currency
            and rate.quote_currency==reporting_currency
            and rate.effective_date==fact.period_end]
        if len(candidates)>1:
            results.append(FxConversion(fact,None,reporting_currency,None,
                "AMBIGUOUS_RATE","Multiple FX observations match the same pair and period end"))
        else:
            results.append(convert_financial_fact(fact,candidates[0] if candidates else None,
                reporting_currency))
    return tuple(results)
