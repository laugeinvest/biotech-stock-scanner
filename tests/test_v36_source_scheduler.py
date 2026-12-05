from datetime import datetime,timezone,timedelta
from v36.source_registry import SourceDefinition,SourceRegistry
from v36.source_scheduler import run_due_sources

NOW=datetime(2026,12,5,12,tzinfo=timezone.utc)

class Adapter:
    def fetch_issuers(self):
        from v36.adapters import AdapterBatch
        return AdapterBatch("SEC EDGAR","US",NOW,"https://www.sec.gov",())

def definition():
    return SourceDefinition("sec","SEC EDGAR","US",True,timedelta(hours=24),
        adapter_factory=Adapter,official_source_url="https://www.sec.gov")

def test_source_runs_when_no_previous_attempt_exists():
    result=run_due_sources(SourceRegistry((definition(),)),{},NOW)
    assert result.coverage[0].state=="SUCCESS"

def test_source_is_skipped_until_cadence_elapsed():
    previous=NOW-timedelta(hours=23)
    result=run_due_sources(SourceRegistry((definition(),)),{"sec":previous},NOW)
    assert result.coverage[0].state=="NOT_RUN"
    assert result.batches==()

def test_source_runs_when_cadence_has_elapsed():
    previous=NOW-timedelta(hours=24)
    result=run_due_sources(SourceRegistry((definition(),)),{"sec":previous},NOW)
    assert result.coverage[0].state=="SUCCESS"

def test_disabled_source_is_reported_without_network_call():
    from dataclasses import replace
    disabled=replace(definition(),enabled=False)
    result=run_due_sources(SourceRegistry((disabled,)),{},NOW)
    assert result.coverage[0].state=="NOT_CONFIGURED"


def test_load_last_attempts_maps_persisted_source_names_to_registry_ids():
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from v36.store import V36Store
    from v36.coverage import SourceCoverage
    from v36.source_scheduler import load_last_attempts
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36.db")
        previous=NOW-timedelta(hours=2)
        store.save_coverage(SourceCoverage("SEC EDGAR","US","SUCCESS",previous,10,10,0))
        result=load_last_attempts(SourceRegistry((definition(),)),store)
        assert result=={"sec":previous}
        store.close()
