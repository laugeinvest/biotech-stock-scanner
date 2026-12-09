"""Fault-isolated execution of configured global discovery adapters."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime,timezone
from urllib.parse import urlparse
from .adapters import AdapterBatch,validate_batch_scope
from .coverage import SourceCoverage
from .source_registry import SourceRegistry

@dataclass(frozen=True)
class SourceRunResult:
    batches: tuple[AdapterBatch,...]
    coverage: tuple[SourceCoverage,...]
    errors: tuple[str,...]

def run_source_registry(registry: SourceRegistry, now: datetime | None=None) -> SourceRunResult:
    now=now or datetime.now(timezone.utc)
    if not isinstance(now, datetime):
        raise TypeError("run timestamp must be a datetime")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("run timestamp must be timezone-aware")
    if not isinstance(registry, SourceRegistry):
        raise TypeError("source runner registry must be a SourceRegistry")
    batches=[]
    coverage=[]
    errors=[]
    for definition in registry.all():
        if not definition.enabled:
            coverage.append(SourceCoverage(definition.source_name,definition.market,"NOT_CONFIGURED",
                None,0,0,0,definition.expected_universe,("Source disabled in registry",)))
            continue
        if definition.adapter_factory is None:
            coverage.append(SourceCoverage(definition.source_name,definition.market,"NOT_CONFIGURED",
                None,0,0,0,definition.expected_universe,("No adapter factory configured",)))
            continue
        try:
            adapter=definition.adapter_factory()
            batch=adapter.fetch_issuers()
            if not isinstance(batch,AdapterBatch):
                raise TypeError("adapter did not return AdapterBatch")
            validate_batch_scope(batch,definition.market)
            if batch.source_name!=definition.source_name:
                raise ValueError("adapter source name does not match registry")
            if batch.retrieved_at > now:
                raise ValueError("adapter retrieval timestamp cannot be in the future")
            if definition.official_source_url:
                official_host=urlparse(definition.official_source_url).netloc.casefold()
                observed_host=urlparse(batch.source_url).netloc.casefold()
                if not official_host or observed_host != official_host:
                    raise ValueError("adapter source URL host does not match configured official source")
            batches.append(batch)
            state="PARTIAL" if batch.warnings or batch.rejected_records else "SUCCESS"
            coverage.append(SourceCoverage(definition.source_name,definition.market,state,
                batch.retrieved_at,batch.discovered_records,len(batch.issuers),
                batch.rejected_records,
                definition.expected_universe,batch.warnings))
        except Exception as exc:
            message=f"{definition.source_id}: {type(exc).__name__}: {exc}"
            errors.append(message)
            coverage.append(SourceCoverage(definition.source_name,definition.market,"FAILED",
                now,0,0,0,definition.expected_universe,(message,)))
    return SourceRunResult(tuple(batches),tuple(coverage),tuple(errors))
