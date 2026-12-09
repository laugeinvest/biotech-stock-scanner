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

    def __post_init__(self):
        if not isinstance(self.issuers, tuple) or any(
            not isinstance(issuer, Issuer) for issuer in self.issuers
        ):
            raise TypeError("global universe issuers must be a tuple of Issuer records")
        issuer_ids = [issuer.issuer_id for issuer in self.issuers]
        if len(issuer_ids) != len(set(issuer_ids)):
            raise ValueError("global universe issuer IDs must be unique")
        if not isinstance(self.source_coverage, tuple) or any(
            not isinstance(item, SourceCoverage) for item in self.source_coverage
        ):
            raise TypeError("global universe coverage must be a tuple of SourceCoverage records")
        coverage_keys = [
            (item.source_name.casefold(), item.market.upper())
            for item in self.source_coverage
        ]
        if len(coverage_keys) != len(set(coverage_keys)):
            raise ValueError("global universe source coverage identities must be unique")
        if not isinstance(self.quarantined_issuer_ids, tuple) or any(
            not isinstance(item, str) or not item.strip()
            for item in self.quarantined_issuer_ids
        ):
            raise TypeError("quarantined issuer IDs must be a tuple of non-empty strings")
        if len(self.quarantined_issuer_ids) != len(set(self.quarantined_issuer_ids)):
            raise ValueError("quarantined issuer IDs must be unique")
        if set(issuer_ids).intersection(self.quarantined_issuer_ids):
            raise ValueError("accepted issuers cannot also be quarantined")
        if not isinstance(self.warnings, tuple) or any(
            not isinstance(item, str) for item in self.warnings
        ):
            raise TypeError("global universe warnings must be a tuple of strings")


def build_global_universe(batches: tuple[AdapterBatch,...]) -> GlobalUniverseSnapshot:
    if not isinstance(batches, (tuple, list)):
        raise TypeError("global universe batches must be a tuple or list")
    grouped={}
    warnings=[]
    batch_keys=set()
    for batch in batches:
        if not isinstance(batch,AdapterBatch):
            raise TypeError("all universe inputs must be validated AdapterBatch objects")
        batch_key=(batch.source_name.casefold(),batch.market.upper())
        if batch_key in batch_keys:
            raise ValueError("global universe contains duplicate source/market batches")
        batch_keys.add(batch_key)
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
        quarantined_count=sum(1 for issuer_id in source_ids if issuer_id in quarantined)
        accepted_count=len(source_ids)-quarantined_count
        rejected_count=batch.rejected_records+quarantined_count
        source_warnings=list(batch.warnings)
        if batch.rejected_records:
            source_warnings.append(
                f"{batch.rejected_records} source record(s) rejected by adapter validation"
            )
        if quarantined_count:
            source_warnings.append(f"{quarantined_count} issuer record(s) quarantined due to cross-source identity conflicts")
        state="PARTIAL" if source_warnings or rejected_count else "SUCCESS"
        coverage.append(SourceCoverage(
            source_name=batch.source_name,
            market=batch.market,
            state=state,
            retrieved_at=batch.retrieved_at,
            discovered_records=batch.discovered_records,
            accepted_issuers=accepted_count,
            rejected_records=rejected_count,
            expected_universe=None,
            warnings=tuple(source_warnings),
        ))

    warnings.append("Issuer records are deduplicated only by exact stable issuer ID and exact record equality; names alone are never merged")
    return GlobalUniverseSnapshot(tuple(accepted),tuple(coverage),tuple(sorted(quarantined)),tuple(warnings))
