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
