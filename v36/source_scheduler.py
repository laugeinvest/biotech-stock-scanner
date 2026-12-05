"""Cadence-aware source execution based on persisted last-attempt timestamps."""
from __future__ import annotations
from datetime import datetime
from .coverage import SourceCoverage
from .source_registry import SourceRegistry
from .source_runner import SourceRunResult,run_source_registry

def run_due_sources(registry: SourceRegistry, last_attempts: dict[str,datetime],
                   now: datetime) -> SourceRunResult:
    if not isinstance(registry, SourceRegistry):
        raise TypeError("scheduler registry must be a SourceRegistry")
    if not isinstance(now, datetime):
        raise TypeError("scheduler timestamp must be a datetime")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("scheduler timestamp must be timezone-aware")
    if not isinstance(last_attempts, dict):
        raise TypeError("last_attempts must be a dictionary keyed by source ID")
    if any(not isinstance(source_id, str) or not source_id.strip()
           for source_id in last_attempts):
        raise ValueError("last_attempts keys must be non-empty source ID strings")
    configured_ids = {definition.source_id for definition in registry.all()}
    unknown_ids = set(last_attempts) - configured_ids
    if unknown_ids:
        raise ValueError(f"last_attempts contains unknown source IDs: {sorted(unknown_ids)}")
    due=[]
    skipped=[]
    for definition in registry.all():
        previous=last_attempts.get(definition.source_id)
        if previous is not None and not isinstance(previous, datetime):
            raise TypeError(f"last attempt for {definition.source_id} must be a datetime")
        if previous is not None and (previous.tzinfo is None or previous.utcoffset() is None):
            raise ValueError(f"last attempt for {definition.source_id} must be timezone-aware")
        if previous is not None and previous > now:
            raise ValueError(f"last attempt for {definition.source_id} cannot be in the future")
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


def load_last_attempts(registry: SourceRegistry, store) -> dict[str,datetime]:
    """Resolve persisted source-name timestamps back to configured source IDs."""
    if not isinstance(registry, SourceRegistry):
        raise TypeError("scheduler registry must be a SourceRegistry")
    loader = getattr(store, "latest_source_attempts", None)
    if not callable(loader):
        raise TypeError("scheduler store must expose latest_source_attempts()")
    persisted=loader()
    if not isinstance(persisted, dict):
        raise TypeError("persisted source attempts must be a dictionary")
    by_name={definition.source_name:definition for definition in registry.all()}
    result={}
    for source_name,row in persisted.items():
        if not isinstance(source_name, str) or not isinstance(row, dict):
            raise ValueError("persisted source attempt rows must be named dictionaries")
        definition=by_name.get(source_name)
        if definition is None:
            continue
        persisted_market=row.get("market")
        if not isinstance(persisted_market, str) or persisted_market.upper() != definition.market.upper():
            raise ValueError(f"persisted source attempt for {source_name} has a market mismatch")
        timestamp=row.get("retrieved_at")
        if not isinstance(timestamp, str) or not timestamp.strip():
            raise ValueError(f"persisted source attempt for {source_name} has no timestamp")
        try:
            parsed=datetime.fromisoformat(timestamp)
        except ValueError as exc:
            raise ValueError(f"persisted source attempt for {source_name} has an invalid timestamp") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError(f"persisted source attempt for {source_name} must be timezone-aware")
        result[definition.source_id]=parsed
    return result
