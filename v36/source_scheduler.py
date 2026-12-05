"""Cadence-aware source execution based on persisted last-attempt timestamps."""
from __future__ import annotations
from datetime import datetime
from .coverage import SourceCoverage
from .source_registry import SourceRegistry
from .source_runner import SourceRunResult,run_source_registry

def run_due_sources(registry: SourceRegistry, last_attempts: dict[str,datetime],
                   now: datetime) -> SourceRunResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("scheduler timestamp must be timezone-aware")
    due=[]
    skipped=[]
    for definition in registry.all():
        previous=last_attempts.get(definition.source_id)
        if previous is not None and (previous.tzinfo is None or previous.utcoffset() is None):
            raise ValueError(f"last attempt for {definition.source_id} must be timezone-aware")
        if not definition.enabled:
            skipped.append(SourceCoverage(definition.source_name,definition.market,"NOT_CONFIGURED",
                None,0,0,0,definition.expected_universe,("Source disabled in registry",)))
        elif previous is not None and now-previous<definition.cadence:
            skipped.append(SourceCoverage(definition.source_name,definition.market,"NOT_RUN",
                previous,0,0,0,definition.expected_universe,("Source cadence has not elapsed",)))
        else:
            due.append(definition)
    result=run_source_registry(SourceRegistry(tuple(due)),now)
    return SourceRunResult(result.batches,tuple(skipped)+result.coverage,result.errors)
