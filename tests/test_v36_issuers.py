import pytest
from v36.issuers import Issuer, IssuerRegistry, Listing

def listing(ticker, exchange, primary=False, country="US", currency="USD"):
    return Listing(ticker, exchange, country, currency, is_primary=primary)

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
