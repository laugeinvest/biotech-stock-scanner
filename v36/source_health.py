"""Operational health view for configured global data sources."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime,timezone
from .source_registry import SourceRegistry
from .store import V36Store

@dataclass(frozen=True)
class SourceHealth:
    source_id: str
    source_name: str
    market: str
    status: str
    last_attempt: datetime | None
    age_hours: float | None
    cadence_hours: float
    reason: str

@dataclass(frozen=True)
class SourceHealthReport:
    sources: tuple[SourceHealth,...]
    healthy_count: int
    stale_count: int
    failed_count: int
    unconfigured_count: int

def build_source_health_report(registry: SourceRegistry, store: V36Store,
                               now: datetime | None=None) -> SourceHealthReport:
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("health assessment timestamp must be timezone-aware")
    attempts=store.latest_source_attempts()
    results=[]
    for definition in registry.all():
        cadence_hours=definition.cadence.total_seconds()/3600
        record=attempts.get(definition.source_name)
        if not definition.enabled or definition.adapter_factory is None:
            results.append(SourceHealth(definition.source_id,definition.source_name,definition.market,
                "NOT_CONFIGURED",None,None,cadence_hours,"Source disabled or adapter not configured"))
            continue
        if record is None:
            results.append(SourceHealth(definition.source_id,definition.source_name,definition.market,
                "UNKNOWN",None,None,cadence_hours,"No completed source attempt is stored"))
            continue
        last=datetime.fromisoformat(record["retrieved_at"])
        if last.tzinfo is None or last.utcoffset() is None:
            status="UNKNOWN"; age=None; reason="Stored source timestamp has no timezone"
        else:
            age=(now-last).total_seconds()/3600
            if record["state"]=="FAILED":
                status="FAILED"; reason="Latest source attempt failed"
            elif age<0:
                status="UNKNOWN"; reason="Latest source timestamp is in the future"
            elif age>cadence_hours*1.5:
                status="STALE"; reason="Latest source attempt exceeds 1.5 times configured cadence"
            else:
                status="HEALTHY"; reason="Latest source attempt is within configured freshness window"
        results.append(SourceHealth(definition.source_id,definition.source_name,definition.market,
            status,last,age,cadence_hours,reason))
    return SourceHealthReport(tuple(results),
        sum(x.status=="HEALTHY" for x in results),
        sum(x.status=="STALE" for x in results),
        sum(x.status=="FAILED" for x in results),
        sum(x.status=="NOT_CONFIGURED" for x in results))
