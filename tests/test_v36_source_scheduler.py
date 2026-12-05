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
