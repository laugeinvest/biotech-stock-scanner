from datetime import datetime,timezone,timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
from v36.adapters import AdapterBatch
from v36.issuers import Issuer,Listing
from v36.source_registry import SourceDefinition,SourceRegistry
from v36.global_discovery import run_global_discovery
from v36.store import V36Store

NOW=datetime(2026,12,5,12,tzinfo=timezone.utc)

class Adapter:
    def fetch_issuers(self):
        return AdapterBatch("SEC EDGAR","US",NOW,"https://www.sec.gov",
            (Issuer("sec:0000000001","Example Bio","ZZ",lei="A"*20,
                listings=(Listing("EXB","NASDAQ","US","USD",isin="US0378331005",is_primary=True),)),))

def registry():
    return SourceRegistry((SourceDefinition("sec","SEC EDGAR","US",True,timedelta(hours=24),
        adapter_factory=Adapter,official_source_url="https://www.sec.gov"),))

def test_global_discovery_runs_persists_and_builds_universe():
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36.db")
        result=run_global_discovery(registry(),store,NOW)
        assert len(result.universe.issuers)==1
        assert result.coverage_saved==1
        assert result.issuer_records_saved==1
        assert result.identifier_observations_saved==2
        identifiers=store.issuer_identifier_rows("sec:0000000001")
        assert {(item["namespace"],item["value"]) for item in identifiers}=={
            ("LEI","A"*20),("ISIN","US0378331005")}
        assert all(item["verified"]==0 for item in identifiers)
        records=store.issuer_record_rows("sec:0000000001")
        assert len(records)==1
        assert records[0]["payload"]["legal_name"]=="Example Bio"
        assert records[0]["source_provenance"]==[{"source_name":"SEC EDGAR","source_url":"https://www.sec.gov"}]
        assert store.latest_source_attempts()["SEC EDGAR"]["state"]=="SUCCESS"
        store.close()

def test_global_discovery_skips_source_until_due():
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36.db")
        store.save_coverage(__import__("v36.coverage",fromlist=["SourceCoverage"]).SourceCoverage(
            "SEC EDGAR","US","SUCCESS",NOW-timedelta(hours=2),1,1,0))
        result=run_global_discovery(registry(),store,NOW)
        assert result.universe.issuers==()
        assert result.skipped_sources==("SEC EDGAR",)
        assert store.issuer_record_rows()==[]
        store.close()


def test_global_discovery_persists_quarantine_adjusted_coverage():
    class ConflictingAdapter:
        def __init__(self,name,legal_name,market):
            self.name=name
            self.legal_name=legal_name
            self.market=market
        def fetch_issuers(self):
            return AdapterBatch(self.name,self.market,NOW,f"https://{self.market.lower()}.example",
                (Issuer("shared-issuer",self.legal_name,self.market),))
    definitions=(
        SourceDefinition("us","US Registry","US",True,timedelta(hours=24),
            adapter_factory=lambda:ConflictingAdapter("US Registry","Example Bio","US")),
        SourceDefinition("ca","CA Registry","CA",True,timedelta(hours=24),
            adapter_factory=lambda:ConflictingAdapter("CA Registry","Different Bio","CA")),
    )
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"conflicts.db")
        result=run_global_discovery(SourceRegistry(definitions),store,NOW)
        assert result.universe.quarantined_issuer_ids==("shared-issuer",)
        rows=store.source_coverage_rows()
        assert len(rows)==2
        assert all(row["state"]=="PARTIAL" for row in rows)
        assert all(row["accepted_issuers"]==0 and row["rejected_records"]==1 for row in rows)
        assert store.issuer_record_rows()==[]
        store.close()
