"""Date-based evidence freshness assessment with explicit unknown and future states."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date

@dataclass(frozen=True)
class FreshnessAssessment:
    status: str
    age_days: int | None
    observed_on: date | None
    as_of: date
    max_age_days: int
    reason: str

def assess_freshness(observed_on: date | str | None, as_of: date | str, max_age_days: int) -> FreshnessAssessment:
    if not isinstance(max_age_days,int) or isinstance(max_age_days,bool) or max_age_days<0:
        raise ValueError("max_age_days must be a non-negative integer")
    try:
        current=date.fromisoformat(as_of) if isinstance(as_of,str) else as_of
    except ValueError as exc:
        raise ValueError("as_of must be an ISO date") from exc
    if not isinstance(current,date):
        raise ValueError("as_of must be a date")
    if observed_on is None or observed_on=="":
        return FreshnessAssessment("UNKNOWN",None,None,current,max_age_days,"Evidence observation date is missing")
    try:
        observed=date.fromisoformat(observed_on) if isinstance(observed_on,str) else observed_on
    except ValueError as exc:
        raise ValueError("observed_on must be an ISO date") from exc
    if not isinstance(observed,date):
        raise ValueError("observed_on must be a date or None")
    age=(current-observed).days
    if age<0:
        return FreshnessAssessment("FUTURE_DATED",age,observed,current,max_age_days,
            "Evidence date is after the assessment date; review source date and timezone")
    if age>max_age_days:
        return FreshnessAssessment("STALE",age,observed,current,max_age_days,
            f"Evidence is {age} days old; freshness limit is {max_age_days} days")
    return FreshnessAssessment("FRESH",age,observed,current,max_age_days,
        f"Evidence is within the {max_age_days}-day freshness window")
