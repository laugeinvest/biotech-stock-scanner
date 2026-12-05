"""One-call orchestration for due global discovery sources and persisted coverage."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from .source_registry import SourceRegistry
from .source_scheduler import load_last_attempts,run_due_sources
from .store import V36Store
from .universe import GlobalUniverseSnapshot,build_global_universe

@dataclass(frozen=True)
class GlobalDiscoveryRun:
    universe: GlobalUniverseSnapshot
    coverage_saved: int
    errors: tuple[str,...]
    skipped_sources: tuple[str,...]

def run_global_discovery(registry: SourceRegistry,store: V36Store,
                         now: datetime | None=None) -> GlobalDiscoveryRun:
    from datetime import timezone
    now=now or datetime.now(timezone.utc)
    last_attempts=load_last_attempts(registry,store)
    result=run_due_sources(registry,last_attempts,now)
    for coverage in result.coverage:
        store.save_coverage(coverage)
    universe=build_global_universe(result.batches)
    skipped=tuple(item.source_name for item in result.coverage if item.state in {"NOT_RUN","NOT_CONFIGURED"})
    return GlobalDiscoveryRun(universe,len(result.coverage),result.errors,skipped)
