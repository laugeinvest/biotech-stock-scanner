"""Outcome ledger and honest evaluation utilities; prevents look-ahead leakage."""
from dataclasses import dataclass
from datetime import date
from math import isfinite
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
        if not all((self.forecast_id,self.issuer_id,self.ticker,self.methodology_version)):
            raise ValueError("forecast identity and methodology version are required")
        if not isinstance(self.horizon_days,int) or isinstance(self.horizon_days,bool) or self.horizon_days <= 0:
            raise ValueError("horizon_days must be a positive integer")
        if self.predicted_direction not in {"UP","DOWN","NEUTRAL"}: raise ValueError("invalid direction")
        if not isfinite(self.predicted_probability_up) or not 0 <= self.predicted_probability_up <= 1: raise ValueError("probability must be finite and in [0,1]")
        if self.price_at_creation is not None and (not isfinite(self.price_at_creation) or self.price_at_creation <= 0): raise ValueError("price must be finite and positive")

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
    if not isfinite(price_at_horizon) or price_at_horizon <= 0: raise ValueError("horizon price must be finite and positive")
    ret=price_at_horizon/forecast.price_at_creation-1.0
    return OutcomeRecord(forecast.forecast_id,measured_on,price_at_horizon,ret,ret>0)

def _paired_values(first,second):
    left=list(first); right=list(second)
    if len(left)!=len(right):
        raise ValueError("evaluation inputs must have equal lengths")
    return list(zip(left,right))

def brier_score(probabilities: Iterable[float], outcomes: Iterable[bool]) -> float | None:
    pairs=_paired_values(probabilities,outcomes)
    if not pairs: return None
    if any(not isfinite(p) or not 0 <= p <= 1 for p,_ in pairs): raise ValueError("probabilities must be finite and in [0,1]")
    if any(not isinstance(outcome,bool) for _,outcome in pairs): raise ValueError("outcomes must be booleans")
    return sum((p-(1.0 if outcome else 0.0))**2 for p,outcome in pairs)/len(pairs)

def directional_accuracy(predictions: Iterable[str], outcomes: Iterable[bool]) -> float | None:
    pairs=_paired_values(predictions,outcomes)
    if any(p not in {"UP","DOWN","NEUTRAL"} for p,_ in pairs): raise ValueError("invalid predicted direction")
    if any(not isinstance(o,bool) for _,o in pairs): raise ValueError("outcomes must be booleans")
    directional=[(p,o) for p,o in pairs if p in {"UP","DOWN"}]
    if not directional: return None
    return sum((p=="UP")==o for p,o in directional)/len(directional)

def max_drawdown(returns: Iterable[float]) -> float | None:
    values=list(returns)
    if not values: return None
    if any(not isfinite(ret) or ret < -1 for ret in values):
        raise ValueError("returns must be finite and cannot be below -100%")
    wealth=peak=1.0; worst=0.0
    for ret in values:
        wealth *= 1+ret; peak=max(peak,wealth)
        if peak>0: worst=max(worst,(peak-wealth)/peak)
    return worst
