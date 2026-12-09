"""Convert conservative ESEF metric candidates to common financial facts."""
from __future__ import annotations
from datetime import date
from .esef_metrics import EsefMetricCandidate
from .esef_resolution import resolve_latest_esef_metric

def to_financial_fact(candidates: tuple[EsefMetricCandidate,...],metric: str,
                      source_name: str="ESEF Inline XBRL"):
    """Return one unverified common fact only when latest candidates reconcile."""
    from .models import FinancialFact
    resolution=resolve_latest_esef_metric(candidates,metric)
    if resolution.status!="CANDIDATE" or resolution.value is None or not resolution.currency:
        return None,resolution
    latest=[item for item in candidates if item.metric==metric and item.period.end==resolution.period_end]
    retrieved=max(item.retrieved_at for item in latest)
    if not hasattr(retrieved,"date"):
        raise ValueError("ESEF retrieval timestamp must be a datetime")
    unit={"cash":"cash","operating_cash_flow":"cash_flow","capex":"capex"}[metric]
    fact=FinancialFact(
        value=resolution.value,
        currency=resolution.currency,
        period_end=resolution.period_end,
        source_url=resolution.source_urls[0],
        source_name=source_name,
        retrieved_at=retrieved.date(),
        unit=unit,
        verified=False,
    )
    return fact,resolution
