from datetime import timedelta
import pytest
from v36.source_registry import SourceDefinition,SourceRegistry

def source(**overrides):
    data={"source_id":"sec-edgar","source_name":"SEC EDGAR","market":"US",
        "enabled":True,"cadence":timedelta(hours=24),
        "credential_env_var":None,"expected_universe":None,
        "official_source_url":"https://www.sec.gov/edgar"}
    data.update(overrides)
    return SourceDefinition(**data)

def test_registry_lists_enabled_sources_and_markets():
    registry=SourceRegistry((source(),source(source_id="edinet",source_name="EDINET",market="JP",enabled=False)))
    assert [item.source_id for item in registry.enabled()]==["sec-edgar"]
    assert registry.markets()==("JP","US")

def test_duplicate_source_ids_are_rejected():
    with pytest.raises(ValueError):
        SourceRegistry((source(),source()))

def test_unknown_universe_denominator_is_preserved():
    assert source().expected_universe is None

def test_invalid_source_cadence_rejected():
    with pytest.raises(ValueError):
        source(cadence=timedelta(seconds=0))

def test_credential_configuration_stores_env_var_name_not_secret():
    item=source(credential_env_var="DART_API_KEY")
    assert item.credential_env_var=="DART_API_KEY"

@pytest.mark.parametrize("url", [
    "http://www.sec.gov/edgar",
    "https:///missing-host",
    "https://user:secret@www.sec.gov/edgar",
])
def test_registry_rejects_unsafe_official_source_urls(url):
    with pytest.raises(ValueError, match="absolute HTTPS URL"):
        source(official_source_url=url)

@pytest.mark.parametrize("env_name", ["dart-key", "1DART_KEY", "DART.KEY", "DART KEY", "éKEY"])
def test_registry_rejects_invalid_credential_environment_names(env_name):
    with pytest.raises(ValueError, match="uppercase environment variable"):
        source(credential_env_var=env_name)

def test_registry_accepts_uppercase_credential_environment_name():
    assert source(credential_env_var="DART_API_KEY").credential_env_var == "DART_API_KEY"
