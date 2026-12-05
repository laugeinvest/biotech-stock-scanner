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
    coverage=[]
    for batch in batches:
        if not isinstance(batch,AdapterBatch):
            raise ValueError("all universe inputs must be validated AdapterBatch objects")
        source_ids=[issuer.issuer_id for issuer in batch.issuers]
        for issuer in batch.issuers:
            grouped.setdefault(issuer.issuer_id,[]).append((issuer,batch))
        # Batch warnings are preserved and reflected as PARTIAL source status.
        state="PARTIAL" if batch.warnings else "SUCCESS"
        coverage.append(SourceCoverage(
            source_name=batch.source_name,
            market=batch.market,
            state=state,
            retrieved_at=batch.retrieved_at,
            discovered_records=len(source_ids),
            accepted_issuers=len(set(source_ids)),
            rejected_records=0,
            expected_universe=None,
            warnings=batch.warnings,
        ))
    accepted=[]
    quarantined=[]
    for issuer_id,entries in sorted(grouped.items()):
        first=entries[0][0]
        if any(issuer!=first for issuer,_ in entries[1:]):
            quarantined.append(issuer_id)
            warnings.append(f"Conflicting source records for issuer ID {issuer_id}; manual identity reconciliation required")
            continue
        accepted.append(first)
    warnings.append("Issuer records are deduplicated only by exact stable issuer ID and exact record equality; names alone are never merged")
    return GlobalUniverseSnapshot(tuple(accepted),tuple(coverage),tuple(quarantined),tuple(warnings))
