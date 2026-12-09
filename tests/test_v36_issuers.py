import pytest
from v36.issuers import CorporateAction, Issuer, IssuerRegistry, Listing, normalize_name

def listing(ticker, exchange, primary=False, country="US", currency="USD", **kwargs):
    return Listing(ticker, exchange, country, currency, is_primary=primary, **kwargs)

def test_one_issuer_can_have_primary_and_secondary_listings():
    registry=IssuerRegistry()
    issuer=Issuer("issuer-001","Example Bio Inc","US",listings=(
        listing("EXB","NASDAQ",True),
        listing("EXB","TSX",False,"CA","CAD"),
    ))
    registry.register(issuer)
    assert len(registry) == 1
    assert registry.owner_of(listing("EXB","TSX",False,"CA","CAD")) == "issuer-001"

def test_listing_cannot_be_assigned_to_two_issuers():
    registry=IssuerRegistry()
    registry.register(Issuer("issuer-001","Example Bio Inc","US",listings=(listing("EXB","NASDAQ",True),)))
    with pytest.raises(ValueError):
        registry.register(Issuer("issuer-002","Other Bio Inc","US",listings=(listing("EXB","NASDAQ",True),)))

def test_listed_issuer_requires_exactly_one_primary_listing():
    with pytest.raises(ValueError):
        Issuer("issuer-001","Example Bio Inc","US",listings=(listing("EXB","NASDAQ"),))

def test_duplicate_issuer_id_is_rejected():
    registry=IssuerRegistry()
    issuer=Issuer("issuer-001","Example Bio Inc","US")
    registry.register(issuer)
    with pytest.raises(ValueError):
        registry.register(issuer)

def test_name_aliases_are_candidates_not_automatic_mergers():
    registry=IssuerRegistry()
    registry.register(Issuer("issuer-001","Example Therapeutics Inc","US",aliases=("Example Tx",)))
    registry.register(Issuer("issuer-002","Example TX Holdings","US",aliases=("Example Tx",)))
    assert registry.find_name_candidates("EXAMPLE TX") == ("issuer-001","issuer-002")

def test_lei_is_unique_across_issuers():
    registry=IssuerRegistry()
    registry.register(Issuer("issuer-001","Example Bio","US",lei="5493001KJTIIGC8Y1R12"))
    with pytest.raises(ValueError):
        registry.register(Issuer("issuer-002","Other Bio","US",lei="5493001KJTIIGC8Y1R12"))

def test_depositary_receipt_requires_ratio():
    with pytest.raises(ValueError):
        listing("EXB","NYSE",False,"US","USD",underlying_listing_key="NASDAQ:EXB:COMMON")

def test_corporate_action_links_existing_issuers_without_merging():
    registry=IssuerRegistry()
    registry.register(Issuer("old-co","Old Bio","US"))
    registry.register(Issuer("new-co","New Bio","US"))
    event=CorporateAction("ca-1","MERGER","2026-06-01","old-co","new-co","https://example.org/merger",True)
    registry.record_corporate_action(event)
    assert len(registry) == 2
    assert registry.corporate_actions_for("old-co") == (event,)

def test_corporate_action_requires_both_issuer_records():
    registry=IssuerRegistry()
    registry.register(Issuer("old-co","Old Bio","US"))
    with pytest.raises(ValueError):
        registry.record_corporate_action(CorporateAction("ca-1","MERGER","2026-06-01","old-co","missing","https://example.org/merger"))


def test_depositary_ratio_rejects_boolean_and_fractional_components():
    with pytest.raises(ValueError):
        listing("EXB","NYSE",False,"US","USD",underlying_listing_key="NASDAQ:EXB:COMMON",depositary_ratio=(True,1))
    with pytest.raises(ValueError):
        listing("EXB","NYSE",False,"US","USD",underlying_listing_key="NASDAQ:EXB:COMMON",depositary_ratio=(1.5,1))

def test_corporate_action_requires_iso_effective_date():
    with pytest.raises(ValueError):
        CorporateAction("ca-2","MERGER","not-a-date","old-co","new-co","https://example.org/merger")



@pytest.mark.parametrize("kwargs", [
    {"source_url":"http://example.org/merger"},
    {"verified":1},
    {"action_type":None},
    {"predecessor_issuer_id":None},
    {"effective_date":"2026-6-1"},
])
def test_corporate_action_rejects_malformed_provenance_and_identity(kwargs):
    values=dict(
        action_id="ca-1",action_type="MERGER",effective_date="2026-06-01",
        predecessor_issuer_id="old-co",successor_issuer_id="new-co",
        source_url="https://example.org/merger",verified=True,
    )
    values.update(kwargs)
    with pytest.raises(ValueError):
        CorporateAction(**values)


def test_issuer_registry_rejects_untyped_records():
    registry=IssuerRegistry()
    with pytest.raises(TypeError,match="Issuer records"):
        registry.register(object())
    with pytest.raises(TypeError,match="CorporateAction"):
        registry.record_corporate_action(object())
