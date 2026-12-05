"""One-call orchestration for due global discovery sources and persisted coverage."""
from __future__ import annotations
from dataclasses import dataclass,replace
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
    issuer_records_saved: int = 0
    identifier_observations_saved: int = 0
    clinical_enrichment: object | None = None
    clinical_enrichment_id: str | None = None
    issuer_profiles_saved: int = 0

def run_global_discovery(registry: SourceRegistry,store: V36Store,
                         now: datetime | None=None,
                         clinical_trials_client=None,
                         max_clinical_issuers: int | None=None,
                         build_profiles: bool = False,
                         biotech_assessments=None,
                         reporting_currency_by_issuer=None) -> GlobalDiscoveryRun:
    from datetime import timezone
    now=now or datetime.now(timezone.utc)
    if not isinstance(now, datetime):
        raise TypeError("now must be a datetime")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("global discovery timestamp must be timezone-aware")
    if not isinstance(registry, SourceRegistry):
        raise TypeError("registry must be a SourceRegistry")
    if not isinstance(build_profiles, bool):
        raise ValueError("build_profiles must be a boolean")
    if max_clinical_issuers is not None and clinical_trials_client is None:
        raise ValueError("max_clinical_issuers requires a ClinicalTrials.gov client")
    if max_clinical_issuers is not None and (
        not isinstance(max_clinical_issuers,int) or isinstance(max_clinical_issuers,bool)
        or max_clinical_issuers<=0
    ):
        raise ValueError("max_clinical_issuers must be a positive integer")
    last_attempts=load_last_attempts(registry,store)
    result=run_due_sources(registry,last_attempts,now)
    universe=build_global_universe(result.batches)
    adjusted={(item.source_name,item.market):item for item in universe.source_coverage}
    persisted_coverage=[
        adjusted.get((coverage.source_name,coverage.market),coverage)
        for coverage in result.coverage
    ]
    save_coverages=getattr(store,"save_coverages",None)
    if callable(save_coverages):
        coverage_saved=save_coverages(tuple(persisted_coverage))
    else:
        for coverage in persisted_coverage:
            store.save_coverage(coverage)
        coverage_saved=len(persisted_coverage)
    provenance_by_issuer={}
    for batch in result.batches:
        for issuer in batch.issuers:
            provenance_by_issuer.setdefault(issuer.issuer_id,[]).append({
                "source_name":batch.source_name,"source_url":batch.source_url
            })
    saved=0
    identifiers_saved=0
    source_by_issuer={}
    for batch in result.batches:
        for issuer in batch.issuers:
            source_by_issuer.setdefault(issuer.issuer_id,[]).append(batch)
    discovery_records = []
    for issuer in universe.issuers:
        provenance=provenance_by_issuer.get(issuer.issuer_id,[])
        identifier_sources=tuple(
            (batch.source_name,batch.source_url,batch.retrieved_at.isoformat())
            for batch in source_by_issuer.get(issuer.issuer_id,[])
        )
        discovery_records.append((issuer,provenance,identifier_sources))
    save_discovery_batch=getattr(store,"save_issuer_discovery_batch",None)
    if callable(save_discovery_batch):
        saved,identifiers_saved=save_discovery_batch(
            tuple(discovery_records),now.date().isoformat())
    else:
        for issuer,provenance,identifier_sources in discovery_records:
            store.save_issuer_snapshot(issuer,now.date().isoformat(),provenance)
            for source_name,source_url,observed_at in identifier_sources:
                identifiers_saved+=store.save_issuer_identifiers_from_snapshot(
                    issuer,source_name,source_url,observed_at)
            saved+=1
    skipped=tuple(item.source_name for item in persisted_coverage if item.state in {"NOT_RUN","NOT_CONFIGURED"})
    clinical_result=None
    clinical_result_id=None
    errors=list(result.errors)
    if clinical_trials_client is not None:
        from .clinical_enrichment import enrich_issuers_with_clinical_trials
        clinical_result=enrich_issuers_with_clinical_trials(
            universe.issuers,clinical_trials_client,max_issuers=max_clinical_issuers)
        clinical_result_id=store.save_clinical_enrichment(
            clinical_result,now.date().isoformat())
        errors.extend(clinical_result.errors)
    profiles_saved=0
    if build_profiles and universe.issuers:
        from .issuer_profile import build_and_store_issuer_profiles
        profiles=build_and_store_issuer_profiles(
            universe,store,now.date().isoformat(),
            biotech_assessments=biotech_assessments,
            clinical_enrichment_run_id=clinical_result_id,
            reporting_currency_by_issuer=reporting_currency_by_issuer,
        )
        profiles_saved=len(profiles)
    return GlobalDiscoveryRun(
        universe,coverage_saved,tuple(errors),skipped,saved,identifiers_saved,
        clinical_result,clinical_result_id,profiles_saved)
