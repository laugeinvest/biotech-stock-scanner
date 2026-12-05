from datetime import timedelta

import pytest

from v36.source_registry import SourceDefinition, SourceRegistry


def definition(**overrides):
    values = dict(
        source_id="sec",
        source_name="SEC EDGAR",
        market="US",
        enabled=True,
        cadence=timedelta(hours=24),
        adapter_factory=lambda: None,
        official_source_url="https://www.sec.gov",
    )
    values.update(overrides)
    return SourceDefinition(**values)


def test_source_registry_accepts_valid_typed_definitions():
    registry = SourceRegistry((definition(),))
    assert registry.get("sec").source_name == "SEC EDGAR"


def test_source_registry_rejects_non_collection_definitions():
    with pytest.raises(TypeError, match="tuple or list"):
        SourceRegistry(iter(()))


@pytest.mark.parametrize("kwargs,expected", [
    ({"source_id": None}, "source ID"),
    ({"source_name": None}, "source name"),
    ({"market": None}, "source market"),
    ({"enabled": 1}, "boolean"),
    ({"cadence": None}, "positive timedelta"),
    ({"cadence": timedelta(0)}, "positive timedelta"),
    ({"adapter_factory": "not-callable"}, "callable"),
])
def test_source_definition_rejects_invalid_configuration(kwargs, expected):
    with pytest.raises(ValueError, match=expected):
        definition(**kwargs)



@pytest.mark.parametrize("url", [None, 42, "http://insecure.example"])
def test_source_definition_rejects_invalid_official_source_url(url):
    with pytest.raises(ValueError, match="official source URL"):
        definition(official_source_url=url)



def test_source_registry_rejects_duplicate_source_names_even_with_different_ids():
    first = definition(source_id="sec-us", source_name="SEC EDGAR")
    second = definition(source_id="sec-global", source_name="sec edgar")
    with pytest.raises(ValueError, match="duplicate source name"):
        SourceRegistry((first, second))
