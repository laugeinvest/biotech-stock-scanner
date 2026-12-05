"""Conservative cross-source universe assembly without fuzzy issuer merging."""
from __future__ import annotations
from dataclasses import dataclass
from .adapters import AdapterBatch
from .issuers import Issuer
from .coverage import SourceCoverage

@dataclass(frozen=True)
class GlobalUniverseSnapshot:
    issuers: tuple[Issuer,...]
    source_coverage: tuple[SourceCoverage,...]
    quarantined_issuer_ids: tuple[str,...]
    warnings: tuple[str,...]

def build_global_universe(batches: tuple[AdapterBatch,...]) -> GlobalUniverseSnapshot:
    grouped={}
    warnings=[]
    for batch in batches:
        if not isinstance(batch,AdapterBatch):
            raise ValueError("all universe inputs must be validated AdapterBatch objects")
        for issuer in batch.issuers:
            grouped.setdefault(issuer.issuer_id,[]).append((issuer,batch))

    accepted=[]
    quarantined=set()
    for issuer_id,entries in sorted(grouped.items()):
        first=entries[0][0]
        if any(issuer!=first for issuer,_ in entries[1:]):
            quarantined.add(issuer_id)
            warnings.append(f"Conflicting source records for issuer ID {issuer_id}; manual identity reconciliation required")
            continue
        accepted.append(first)

    coverage=[]
    for batch in batches:
        source_ids=[issuer.issuer_id for issuer in batch.issuers]
        rejected=sum(1 for issuer_id in source_ids if issuer_id in quarantined)
        accepted_count=len(source_ids)-rejected
        source_warnings=list(batch.warnings)
        if rejected:
            source_warnings.append(f"{rejected} issuer record(s) quarantined due to cross-source identity conflicts")
        state="PARTIAL" if source_warnings or rejected else "SUCCESS"
        coverage.append(SourceCoverage(
            source_name=batch.source_name,
            market=batch.market,
            state=state,
            retrieved_at=batch.retrieved_at,
            discovered_records=len(source_ids),
            accepted_issuers=accepted_count,
            rejected_records=rejected,
            expected_universe=None,
            warnings=tuple(source_warnings),
        ))

    warnings.append("Issuer records are deduplicated only by exact stable issuer ID and exact record equality; names alone are never merged")
    return GlobalUniverseSnapshot(tuple(accepted),tuple(coverage),tuple(sorted(quarantined)),tuple(warnings))
