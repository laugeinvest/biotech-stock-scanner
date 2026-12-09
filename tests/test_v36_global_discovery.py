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

def test_global_discovery_optionally_runs_and_persists_clinical_enrichment():
    from v36.clinical_trials import normalize_clinical_study

    class ClinicalClient:
        def __init__(self):
            self.queried=[]
        def search_issuer(self,issuer,**kwargs):
            self.queried.append(issuer.issuer_id)
            study=normalize_clinical_study({
                "protocolSection":{
                    "identificationModule":{
                        "nctId":"NCT00000001",
                        "briefTitle":"Example Bio Phase 2 Study",
                        "organization":{"fullName":"Example Bio"},
                    },
                    "designModule":{"phases":["PHASE2"]},
                    "statusModule":{"overallStatus":"RECRUITING"},
                }
            },NOW)
            return (study,),(),()

    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36-clinical.db")
        client=ClinicalClient()
        result=run_global_discovery(
            registry(),store,NOW,clinical_trials_client=client)
        assert client.queried==["sec:0000000001"]
        assert result.clinical_enrichment is not None
        assert len(result.clinical_enrichment.studies)==1
        assert len(result.clinical_enrichment.sponsor_matches)==1
        assert result.clinical_enrichment.sponsor_matches[0].status=="EXACT_NAME_REVIEW"
        rows=store.clinical_enrichment_rows("2026-12-05")
        assert len(rows)==1
        assert rows[0]["run_id"]==result.clinical_enrichment_id
        assert rows[0]["payload"]["studies"][0]["nct_id"]=="NCT00000001"
        store.close()


def test_global_discovery_clinical_enrichment_limit_is_explicit():
    class MultiIssuerAdapter:
        def fetch_issuers(self):
            return AdapterBatch("SEC EDGAR","US",NOW,"https://www.sec.gov",(
                Issuer("issuer-b","Beta Bio","US"),
                Issuer("issuer-a","Alpha Bio","US"),
            ))

    class ClinicalClient:
        def __init__(self):
            self.queried=[]
        def search_issuer(self,issuer,**kwargs):
            self.queried.append(issuer.issuer_id)
            return (),(),()

    multi_registry=SourceRegistry((SourceDefinition(
        "sec","SEC EDGAR","US",True,timedelta(hours=24),
        adapter_factory=MultiIssuerAdapter,official_source_url="https://www.sec.gov"),))
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36-clinical-limit.db")
        client=ClinicalClient()
        result=run_global_discovery(
            multi_registry,store,NOW,clinical_trials_client=client,
            max_clinical_issuers=1)
        assert client.queried==["issuer-a"]
        states={item.issuer_id:item.state for item in result.clinical_enrichment.coverage}
        assert states=={"issuer-a":"SUCCESS","issuer-b":"NOT_RUN"}
        store.close()



def test_global_discovery_can_build_and_persist_unified_issuer_profiles():
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36-profiles.db")
        result=run_global_discovery(registry(),store,NOW,build_profiles=True)
        assert result.issuer_profiles_saved==1
        rows=store.issuer_profile_rows("sec:0000000001")
        assert len(rows)==1
        assert rows[0]["payload"]["biotech_assessment"]["triage_status"]=="UNKNOWN"
        assert "No biotech-specific evidence" in rows[0]["payload"]["warnings"][0]
        store.close()


def test_global_discovery_profiles_include_persisted_clinical_snapshot():
    from v36.clinical_trials import normalize_clinical_study

    class ClinicalClient:
        def search_issuer(self,issuer,**kwargs):
            study=normalize_clinical_study({
                "protocolSection":{
                    "identificationModule":{
                        "nctId":"NCT00000002",
                        "briefTitle":"Example Bio Phase 2 Study",
                        "organization":{"fullName":"Example Bio"},
                    },
                    "designModule":{"phases":["PHASE2"]},
                    "statusModule":{"overallStatus":"RECRUITING"},
                }
            },NOW)
            return (study,),(),()

    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36-clinical-profiles.db")
        result=run_global_discovery(
            registry(),store,NOW,clinical_trials_client=ClinicalClient(),
            build_profiles=True,
        )
        assert result.issuer_profiles_saved==1
        profile=store.issuer_profile_rows("sec:0000000001")[0]["payload"]
        assert profile["clinical_trial_links"][0]["study"]["nct_id"]=="NCT00000002"
        assert "manual entity verification required" in " ".join(profile["warnings"])
        store.close()


def test_global_discovery_profile_generation_is_opt_in():
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"v36-no-profiles.db")
        result=run_global_discovery(registry(),store,NOW)
        assert result.issuer_profiles_saved==0
        assert store.issuer_profile_rows()==[]
        store.close()



def test_global_discovery_rejects_naive_timestamp_before_running_sources():
    from datetime import datetime
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"naive-now.db")
        try:
            import pytest
            with pytest.raises(ValueError,match="timezone-aware"):
                run_global_discovery(registry(),store,datetime(2026,12,5,12))
        finally:
            store.close()


def test_global_discovery_rejects_non_datetime_timestamp():
    import pytest
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"bad-now.db")
        try:
            with pytest.raises(TypeError,match="must be a datetime"):
                run_global_discovery(registry(),store,"2026-12-05")
        finally:
            store.close()



def test_global_discovery_reports_new_rows_not_repeated_snapshot_attempts():
    with TemporaryDirectory() as folder:
        store=V36Store(Path(folder)/"idempotent-global-discovery.db")
        short_registry=SourceRegistry((SourceDefinition(
            "sec","SEC EDGAR","US",True,timedelta(hours=1),
            adapter_factory=Adapter,official_source_url="https://www.sec.gov",
        ),))
        first=run_global_discovery(short_registry,store,NOW)
        later=NOW+timedelta(hours=2)
        second=run_global_discovery(short_registry,store,later)
        assert first.issuer_records_saved==1
        assert second.issuer_records_saved==0
        assert len(store.issuer_record_rows("sec:0000000001"))==1
        assert len(store.issuer_identifier_rows("sec:0000000001"))==2
        store.close()
