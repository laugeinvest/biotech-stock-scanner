from datetime import datetime,timezone,timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
from v36.coverage import SourceCoverage
from v36.source_registry import SourceRegistry
from v36.source_health import build_source_health_report
from v36.store import V36Store
from datetime import timedelta
NOW=datetime(2026,12,5,12,tzinfo=timezone.utc)
def definition():
    from v36.source_registry import SourceDefinition
    return SourceDefinition("sec","SEC EDGAR","US",True,timedelta(hours=24),
        adapter_factory=object,official_source_url="https://www.sec.gov")

def test_source_health_distinguishes_healthy_stale_failed_and_unknown():
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36.db")
        store.save_coverage(SourceCoverage("SEC EDGAR","US","SUCCESS",NOW-timedelta(hours=2),10,10,0))
        registry=SourceRegistry((definition(),))
        report=build_source_health_report(registry,store,NOW)
        assert report.sources[0].status=="HEALTHY"
        store.save_coverage(SourceCoverage("SEC EDGAR","US","FAILED",NOW-timedelta(hours=30),0,0,0))
        report=build_source_health_report(registry,store,NOW)
        assert report.sources[0].status=="FAILED"
        store.close()

def test_source_health_marks_unconfigured_adapter():
    from dataclasses import replace
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36.db")
        item=replace(definition(),adapter_factory=None)
        report=build_source_health_report(SourceRegistry((item,)),store,NOW)
        assert report.sources[0].status=="NOT_CONFIGURED"
        store.close()

def test_source_health_unknown_when_no_attempt_exists():
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36.db")
        report=build_source_health_report(SourceRegistry((definition(),)),store,NOW)
        assert report.sources[0].status=="UNKNOWN"
        store.close()

def test_source_health_stale_after_cadence_grace_window():
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36.db")
        store.save_coverage(SourceCoverage("SEC EDGAR","US","SUCCESS",NOW-timedelta(hours=40),10,10,0))
        report=build_source_health_report(SourceRegistry((definition(),)),store,NOW)
        assert report.sources[0].status=="STALE"
        store.close()
