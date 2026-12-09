import pytest
from v36.global_sources import build_default_global_registry

def test_default_registry_exposes_global_source_catalog_but_does_not_claim_connectors():
    registry=build_default_global_registry()
    assert len(registry.all())==11
    assert {item.source_id for item in registry.all()} >= {
        "sec-edgar","asx-directory","sedar-plus","uk-fca-rns",
        "esef-eu","dk-oam-public-api","edinet-jp","dart-kr","hkexnews","clinicaltrials-global"
    }
    assert registry.enabled()==()
    assert all(item.expected_universe is None for item in registry.all())

def test_injected_factory_enables_only_that_source():
    class Adapter: pass
    registry=build_default_global_registry({"sec-edgar":Adapter})
    assert [item.source_id for item in registry.enabled()]==["sec-edgar"]

def test_unknown_source_factory_rejected():
    with pytest.raises(ValueError):
        build_default_global_registry({"random-source":object})


def test_runtime_registry_enables_only_regulators_with_runtime_keys():
    from v36.global_sources import build_runtime_global_registry
    registry=build_runtime_global_registry()
    assert registry.enabled()==()
    configured=build_runtime_global_registry(edinet_api_key="runtime-edinet",
        dart_api_key="runtime-dart")
    assert {item.source_id for item in configured.enabled()}=={"edinet-jp","dart-kr"}


def test_runtime_registry_can_enable_sec_with_identifying_user_agent():
    from v36.global_sources import build_runtime_global_registry
    registry=build_runtime_global_registry(sec_user_agent="BiotechScanner contact ops@example.org")
    assert [item.source_id for item in registry.enabled()]==["sec-edgar"]
    assert registry.get("sec-edgar").credential_env_var is None

def test_sec_registry_name_matches_concrete_adapter_contract():
    from v36.sec_edgar import SecEdgarAdapter
    registry = build_default_global_registry({"sec-edgar": lambda: None})
    assert registry.get("sec-edgar").source_name == SecEdgarAdapter.source_name


def test_sec_adapter_is_accepted_by_global_source_runner():
    from datetime import datetime, timezone
    from v36.adapters import AdapterBatch
    from v36.global_sources import build_default_global_registry
    from v36.issuers import Issuer
    from v36.source_runner import run_source_registry
    from v36.sec_edgar import SecEdgarAdapter

    class FakeSecAdapter:
        source_name = SecEdgarAdapter.source_name
        market = "US"
        def fetch_issuers(self):
            return AdapterBatch(
                source_name=self.source_name,
                market="US",
                retrieved_at=datetime(2026, 12, 5, tzinfo=timezone.utc),
                source_url="https://www.sec.gov/files/company_tickers_exchange.json",
                issuers=(Issuer("sec-cik-0000000001", "Example Bio", "US"),),
                warnings=(),
            )

    registry = build_default_global_registry({"sec-edgar": FakeSecAdapter})
    result = run_source_registry(registry, datetime(2026, 12, 5, tzinfo=timezone.utc))
    assert result.errors == ()
    assert len(result.batches) == 1
    assert result.coverage[0].state == "SUCCESS"


def test_edinet_and_dart_registry_hosts_match_their_concrete_api_endpoints():
    registry = build_default_global_registry()
    assert registry.get("edinet-jp").official_source_url == "https://api.edinet-fsa.go.jp"
    assert registry.get("dart-kr").official_source_url == "https://opendart.fss.or.kr"


def test_unknown_credential_source_id_is_rejected():
    with pytest.raises(ValueError, match="credential_env_vars"):
        build_default_global_registry(credential_env_vars={"made-up-source":"API_KEY"})


def test_registry_mapping_arguments_must_be_mappings():
    with pytest.raises(TypeError, match="adapter_factories"):
        build_default_global_registry(adapter_factories=[])


def test_credential_env_var_is_validated_for_known_source():
    with pytest.raises(ValueError, match="environment variable"):
        build_default_global_registry(credential_env_vars={"edinet-jp":"BAD-NAME"})


def test_danish_oam_public_api_is_catalogued_but_not_enabled_without_adapter():
    registry = build_default_global_registry()
    source = registry.get("dk-oam-public-api")
    assert source.market == "DK"
    assert source.official_source_url == "https://api.finanstilsynet.dk/ESAP_PublicAPI/v1"
    assert source.enabled is False
    assert source.adapter_factory is None


def test_runtime_registry_can_enable_companies_house_identity_without_claiming_listing():
    from v36.global_sources import build_runtime_global_registry
    registry = build_runtime_global_registry(
        companies_house_api_key="runtime-key", companies_house_query="biotech")
    assert [item.source_id for item in registry.enabled()] == ["uk-companies-house"]
    assert registry.get("uk-companies-house").market == "GB"
