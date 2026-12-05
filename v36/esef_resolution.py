"""Conservative latest-period ESEF metric resolution with ambiguity surfaced."""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from .esef_metrics import EsefMetricCandidate

@dataclass(frozen=True)
class EsefMetricResolution:
    metric: str
    status: str
    value: Decimal | None
    currency: str | None
    period_start: object | None
    period_end: object | None
    candidate_count: int
    source_urls: tuple[str,...]
    warning: str

def resolve_latest_esef_metric(candidates: tuple[EsefMetricCandidate,...],
                               metric: str) -> EsefMetricResolution:
    rows=[row for row in candidates if row.metric==metric]
    if not rows:
        return EsefMetricResolution(metric,"MISSING",None,None,None,None,0,(),
            "No eligible ESEF candidate was extracted")
    latest=max(row.period.end for row in rows)
    rows=[row for row in rows if row.period.end==latest]
    periods={(row.period.start,row.period.end,row.period.instant) for row in rows}
    if len(periods)!=1:
        return EsefMetricResolution(metric,"AMBIGUOUS_PERIOD",None,None,None,latest,len(rows),
            tuple(sorted({row.source_url for row in rows})),"Latest candidates use different reporting periods")
    units={row.unit for row in rows}
    if len(units)!=1 or None in units:
        return EsefMetricResolution(metric,"INCOMPARABLE_UNIT",None,None,None,latest,len(rows),
            tuple(sorted({row.source_url for row in rows})),"Latest candidates have missing or mixed units")
    values={row.value for row in rows}
    if len(values)!=1:
        return EsefMetricResolution(metric,"AMBIGUOUS_VALUE",None,None,None,latest,len(rows),
            tuple(sorted({row.source_url for row in rows})),"Conflicting latest values were not selected")
    unit=next(iter(units))
    currency=None
    if unit.startswith("iso4217:"):
        currency=unit.split(":",1)[1]
        if len(currency)!=3 or not currency.isalpha() or not currency.isupper():
            return EsefMetricResolution(metric,"INCOMPARABLE_UNIT",None,None,None,latest,len(rows),
                tuple(sorted({row.source_url for row in rows})),"Invalid ISO 4217 unit")
    elif metric in {"cash","capex","operating_cash_flow"}:
        return EsefMetricResolution(metric,"INCOMPARABLE_UNIT",None,None,None,latest,len(rows),
            tuple(sorted({row.source_url for row in rows})),"Financial amount unit is not an ISO 4217 currency")
    period=rows[0].period
    return EsefMetricResolution(metric,"CANDIDATE",next(iter(values)),currency,
        period.start,period.end,len(rows),tuple(sorted({row.source_url for row in rows})),
        "Candidate only; verify dimensions, consolidated scope, taxonomy and filing context")
