from datetime import date,datetime,timezone
import pytest
from v36.adapters import AdapterBatch
from v36.regulator_adapters import EdinetDailyAdapter,DartDirectoryAdapter

class Edinet:
    def fetch_batch(self,day):
        assert day==date(2026,12,5)
        return AdapterBatch("Japan FSA EDINET filings","JP",
            datetime(2026,12,5,tzinfo=timezone.utc),"https://api.edinet-fsa.go.jp",())

class Dart:
    def fetch_batch(self):
        return AdapterBatch("South Korea DART Open API","KR",
            datetime(2026,12,5,tzinfo=timezone.utc),"https://opendart.fss.or.kr",())

def test_edinet_wrapper_matches_common_adapter_contract():
    adapter=EdinetDailyAdapter(Edinet(),date(2026,12,5))
    assert adapter.fetch_issuers().market=="JP"

def test_dart_wrapper_matches_common_adapter_contract():
    adapter=DartDirectoryAdapter(Dart())
    assert adapter.fetch_issuers().market=="KR"


def test_runtime_keys_create_only_matching_regulator_factories():
    from v36.regulator_adapters import configured_regulator_factories
    assert configured_regulator_factories()=={}
    factories=configured_regulator_factories(edinet_api_key="edinet-secret")
    assert set(factories)=={"edinet-jp"}
    assert factories["edinet-jp"]().market=="JP"
    factories=configured_regulator_factories(dart_api_key="dart-secret")
    assert set(factories)=={"dart-kr"}
    assert factories["dart-kr"]().market=="KR"


def test_edinet_runtime_registry_reaches_common_runner_and_coverage(monkeypatch):
    from v36 import regulator_adapters
    from v36.global_sources import build_runtime_global_registry
    from v36.source_runner import run_source_registry

    class RuntimeEdinetClient:
        def __init__(self, api_key):
            assert api_key == "fixture-edinet-key"

        def fetch_batch(self, day):
            assert day == date(2026, 12, 5)
            return AdapterBatch(
                "Japan FSA EDINET filings", "JP",
                datetime(2026, 12, 5, tzinfo=timezone.utc),
                "https://api.edinet-fsa.go.jp", (),
            )

    monkeypatch.setattr(regulator_adapters, "EdinetClient", RuntimeEdinetClient)
    registry = build_runtime_global_registry(
        edinet_api_key="fixture-edinet-key",
        edinet_filing_date=date(2026, 12, 5),
    )
    result = run_source_registry(registry, datetime(2026, 12, 5, tzinfo=timezone.utc))

    edinet_coverage = next(row for row in result.coverage if row.market == "JP")
    assert edinet_coverage.source_name == "Japan FSA EDINET filings"
    assert edinet_coverage.state == "SUCCESS"
    assert edinet_coverage.discovered_records == 0
    assert result.errors == ()
    assert len(result.batches) == 1
    assert result.batches[0].source_name == "Japan FSA EDINET filings"


def test_companies_house_identity_adapter_never_invents_listing():
    from v36.regulator_adapters import CompaniesHouseIdentityAdapter
    from v36.companies_house import CompaniesHouseCandidate

    class FakeClient:
        def search_companies(self, query):
            assert query == "biotech"
            return (CompaniesHouseCandidate(
                "SC123456", "Example Therapeutics Ltd", "active", "ltd",
                "https://api.company-information.service.gov.uk/company/SC123456",
                "https://api.company-information.service.gov.uk/search/companies?q=biotech",
                datetime(2026, 12, 8, tzinfo=timezone.utc),
            ),)

    batch = CompaniesHouseIdentityAdapter(FakeClient(), "biotech").fetch_issuers()
    assert batch.market == "GB"
    assert batch.issuers[0].issuer_id == "gb-companies-house-SC123456"
    assert batch.issuers[0].listings == ()
    assert "listing is not verified" in batch.warnings[0]
    assert batch.source_url == "https://api.company-information.service.gov.uk/search/companies"



def test_companies_house_runtime_registry_reaches_common_runner_and_coverage(monkeypatch):
    from v36 import regulator_adapters
    from v36.companies_house import CompaniesHouseCandidate
    from v36.global_sources import build_runtime_global_registry
    from v36.source_runner import run_source_registry

    class RuntimeCompaniesHouseClient:
        def __init__(self, api_key):
            assert api_key == "fixture-companies-house-key"

        def search_companies(self, query):
            assert query == "biotech"
            return (CompaniesHouseCandidate(
                "SC123456", "Example Therapeutics Ltd", "active", "ltd",
                "https://api.company-information.service.gov.uk/company/SC123456",
                "https://api.company-information.service.gov.uk/search/companies?q=biotech",
                datetime(2026, 12, 8, tzinfo=timezone.utc),
            ),)

    monkeypatch.setattr(regulator_adapters, "CompaniesHouseClient", RuntimeCompaniesHouseClient)
    registry = build_runtime_global_registry(
        companies_house_api_key="fixture-companies-house-key",
        companies_house_query="biotech",
    )
    result = run_source_registry(registry, datetime(2026, 12, 8, tzinfo=timezone.utc))

    uk = next(row for row in result.coverage if row.market == "GB")
    assert uk.source_name == "UK Companies House company identity"
    assert uk.state == "PARTIAL"
    assert uk.discovered_records == 1
    assert uk.accepted_issuers == 1
    assert result.errors == ()
    assert len(result.batches) == 1
    assert result.batches[0].issuers[0].issuer_id == "gb-companies-house-SC123456"
    assert result.batches[0].issuers[0].listings == ()
    assert "exchange listing is not verified" in result.batches[0].warnings[0]
    assert result.batches[0].retrieved_at == datetime(2026, 12, 8, tzinfo=timezone.utc)

def test_companies_house_requires_runtime_query_and_enables_only_uk_identity():
    from v36.regulator_adapters import configured_regulator_factories
    with pytest.raises(ValueError, match="query"):
        configured_regulator_factories(companies_house_api_key="runtime-key")
    factories = configured_regulator_factories(
        companies_house_api_key="runtime-key", companies_house_query="biotech")
    assert set(factories) == {"uk-companies-house"}
    assert factories["uk-companies-house"]().market == "GB"
