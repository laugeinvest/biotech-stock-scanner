"""Outcome ledger and honest evaluation utilities; prevents look-ahead leakage."""
from dataclasses import dataclass
from datetime import date
from typing import Iterable

@dataclass(frozen=True)
class ForecastRecord:
    forecast_id: str
    issuer_id: str
    ticker: str
    created_on: date
    horizon_days: int
    predicted_direction: str
    predicted_probability_up: float
    methodology_version: str
    price_at_creation: float | None = None
    def __post_init__(self):
        if self.horizon_days <= 0: raise ValueError("horizon_days must be positive")
        if self.predicted_direction not in {"UP","DOWN","NEUTRAL"}: raise ValueError("invalid direction")
        if not 0 <= self.predicted_probability_up <= 1: raise ValueError("probability must be in [0,1]")
        if self.price_at_creation is not None and self.price_at_creation <= 0: raise ValueError("price must be positive")

@dataclass(frozen=True)
class OutcomeRecord:
    forecast_id: str
    measured_on: date
    price_at_horizon: float
    total_return: float
    outcome_up: bool

def resolve_outcome(forecast: ForecastRecord, measured_on: date, price_at_horizon: float) -> OutcomeRecord:
    if forecast.price_at_creation is None: raise ValueError("baseline price is required")
    if measured_on < forecast.created_on: raise ValueError("outcome date cannot precede forecast")
    if (measured_on-forecast.created_on).days < forecast.horizon_days: raise ValueError("forecast horizon has not elapsed")
    if price_at_horizon <= 0: raise ValueError("horizon price must be positive")
    ret=price_at_horizon/forecast.price_at_creation-1.0
    return OutcomeRecord(forecast.forecast_id,measured_on,price_at_horizon,ret,ret>0)

def brier_score(probabilities: Iterable[float], outcomes: Iterable[bool]) -> float | None:
    pairs=list(zip(probabilities,outcomes))
    if not pairs: return None
    if any(not 0 <= p <= 1 for p,_ in pairs): raise ValueError("probabilities must be in [0,1]")
    return sum((p-(1.0 if outcome else 0.0))**2 for p,outcome in pairs)/len(pairs)

def directional_accuracy(predictions: Iterable[str], outcomes: Iterable[bool]) -> float | None:
    pairs=[(p,o) for p,o in zip(predictions,outcomes) if p in {"UP","DOWN"}]
    if not pairs: return None
    return sum((p=="UP")==o for p,o in pairs)/len(pairs)

def max_drawdown(returns: Iterable[float]) -> float | None:
    values=list(returns)
    if not values: return None
    wealth=peak=1.0; worst=0.0
    for ret in values:
        wealth *= 1+ret; peak=max(peak,wealth)
        if peak>0: worst=max(worst,(peak-wealth)/peak)
    return worst
