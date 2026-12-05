import pytest
from v36.issuer_identifiers import IssuerIdentifier,IssuerIdentifierRegistry

def identifier(issuer="issuer-a",namespace="LEI",value="5493001KJTIIGC8Y1R12",**kwargs):
    return IssuerIdentifier(issuer,namespace,value,"https://registry.example/record",True,**kwargs)

def test_registers_multiple_independent_identifiers_for_one_issuer():
    registry=IssuerIdentifierRegistry()
    registry.register(identifier())
    registry.register(identifier(namespace="SEC_CIK",value="1234567"))
    registry.register(identifier(namespace="EDINET",value="E12345"))
    assert len(registry.identifiers_for("issuer-a"))==3

def test_same_identifier_cannot_be_assigned_to_two_issuers():
    registry=IssuerIdentifierRegistry()
    registry.register(identifier())
    with pytest.raises(ValueError):
        registry.register(identifier(issuer="issuer-b"))

def test_identifier_formats_are_validated_by_namespace():
    with pytest.raises(ValueError):
        identifier(namespace="EDINET",value="bad")
    with pytest.raises(ValueError):
        identifier(namespace="DART_CORP",value="123")

def test_validity_dates_must_be_ordered_iso_dates():
    with pytest.raises(ValueError):
        identifier(valid_from="2026-12-01",valid_to="2026-01-01")

def test_verified_identifier_is_not_downgraded_by_unverified_duplicate():
    registry=IssuerIdentifierRegistry()
    registry.register(identifier())
    registry.register(IssuerIdentifier("issuer-a","LEI","5493001KJTIIGC8Y1R12",
        "https://registry.example/other",False))
    assert registry.identifiers_for("issuer-a")[0].verified is True

def test_identifier_requires_https_provenance():
    with pytest.raises(ValueError):
        IssuerIdentifier("issuer-a","SEC_CIK","123","http://example.org",True)


def test_sec_cik_is_canonicalized_to_ten_digits():
    record=identifier(namespace="SEC_CIK",value="123")
    assert record.value=="0000000123"

def test_invalid_isin_is_rejected():
    with pytest.raises(ValueError):
        identifier(namespace="ISIN",value="123")


def test_register_many_is_atomic_when_later_identifier_conflicts():
    registry=IssuerIdentifierRegistry()
    registry.register(identifier(issuer="issuer-a",namespace="SEC_CIK",value="123"))
    before=len(registry)
    with pytest.raises(ValueError):
        registry.register_many((
            identifier(issuer="issuer-b",namespace="EDINET",value="E12345"),
            identifier(issuer="issuer-c",namespace="SEC_CIK",value="123"),
        ))
    assert len(registry)==before
    assert registry.owner("EDINET","E12345") is None

def test_verified_flag_must_be_boolean_not_truthy_integer():
    with pytest.raises(ValueError):
        IssuerIdentifier("issuer-a", "SEC_CIK", "123",
                         "https://registry.example/record", 1)


def test_validity_dates_must_be_iso_date_strings():
    with pytest.raises(ValueError):
        identifier(valid_from=20261201)
    with pytest.raises(ValueError):
        identifier(valid_to=20261231)



@pytest.mark.parametrize("kwargs", [
    {"issuer": None},
    {"namespace": None},
    {"value": None},
])
def test_identifier_rejects_non_string_identity_fields(kwargs):
    with pytest.raises(ValueError):
        IssuerIdentifier(
            kwargs.get("issuer", "issuer-a"),
            kwargs.get("namespace", "LEI"),
            kwargs.get("value", "5493001KJTIIGC8Y1R12"),
            "https://registry.example/record",
            True,
        )


def test_identifier_rejects_noncanonical_validity_date():
    with pytest.raises(ValueError, match="canonical"):
        identifier(valid_from="20261201")


@pytest.mark.parametrize("namespace,value", [
    ("SEDOL", "ABC123"),
    ("FIGI", "BADFIGI00001"),
])
def test_identifier_rejects_malformed_sedol_and_figi(namespace, value):
    with pytest.raises(ValueError):
        identifier(namespace=namespace, value=value)


def test_identifier_registry_rejects_invalid_batch_before_mutation():
    registry = IssuerIdentifierRegistry()
    with pytest.raises(TypeError, match="tuple or list"):
        registry.register_many(iter(()))
    with pytest.raises(TypeError, match="IssuerIdentifier"):
        registry.register_many((identifier(), object()))
    assert len(registry) == 0
