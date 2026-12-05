import pytest
from v36.global_sources import build_default_global_registry

def test_default_registry_exposes_global_source_catalog_but_does_not_claim_connectors():
    registry=build_default_global_registry()
    assert len(registry.all())==9
    assert {item.source_id for item in registry.all()} >= {
        "sec-edgar","asx-directory","sedar-plus","uk-fca-rns",
        "esef-eu","edinet-jp","dart-kr","hkexnews","clinicaltrials-global"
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
