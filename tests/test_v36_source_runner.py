from datetime import datetime,timezone,timedelta
from v36.adapters import AdapterBatch
from v36.issuers import Issuer
from v36.source_registry import SourceDefinition,SourceRegistry
from v36.source_runner import run_source_registry

NOW=datetime(2026,12,5,tzinfo=timezone.utc)

class GoodAdapter:
    def fetch_issuers(self):
        return AdapterBatch("SEC EDGAR","US",NOW,"https://www.sec.gov/edgar",
            (Issuer("sec:0000000123","Example Bio","US"),))

class WrongMarketAdapter:
    def fetch_issuers(self):
        return AdapterBatch("SEC EDGAR","JP",NOW,"https://www.sec.gov/edgar",())

def definition(factory,**overrides):
    data={"source_id":"sec","source_name":"SEC EDGAR","market":"US","enabled":True,
        "cadence":timedelta(hours=24),"adapter_factory":factory,
        "official_source_url":"https://www.sec.gov/edgar"}
    data.update(overrides)
    return SourceDefinition(**data)

def test_runner_executes_adapter_and_returns_success_coverage():
    result=run_source_registry(SourceRegistry((definition(GoodAdapter),)),NOW)
    assert len(result.batches)==1
    assert result.coverage[0].state=="SUCCESS"
    assert result.coverage[0].accepted_issuers==1

def test_runner_isolates_failed_source_and_continues_other_sources():
    good=definition(GoodAdapter)
    bad=definition(lambda: (_ for _ in ()).throw(RuntimeError("network down")),
        source_id="edinet",source_name="EDINET",market="JP")
    result=run_source_registry(SourceRegistry((bad,good)),NOW)
    assert len(result.batches)==1
    assert [row.state for row in result.coverage]==["FAILED","SUCCESS"]
    assert len(result.errors)==1

def test_runner_rejects_adapter_market_mismatch():
    result=run_source_registry(SourceRegistry((definition(WrongMarketAdapter),)),NOW)
    assert result.batches==()
    assert result.coverage[0].state=="FAILED"

def test_disabled_source_is_reported_as_not_configured():
    result=run_source_registry(SourceRegistry((definition(GoodAdapter,enabled=False),)),NOW)
    assert result.coverage[0].state=="NOT_CONFIGURED"
    assert result.batches==()

def test_naive_run_timestamp_rejected():
    import pytest
    with pytest.raises(ValueError):
        run_source_registry(SourceRegistry(),datetime(2026,12,5))
