import pytest

from v36.issuers import Issuer, Listing


def listing(**overrides):
    values = dict(
        ticker="EXB", exchange="NASDAQ", country="US", currency="USD",
        isin="US0378331005", is_primary=True,
    )
    values.update(overrides)
    return Listing(**values)


def test_listing_rejects_non_string_identity_fields():
    with pytest.raises(ValueError, match="ticker"):
        listing(ticker=None)
    with pytest.raises(ValueError, match="exchange"):
        listing(exchange=None)
    with pytest.raises(ValueError, match="country"):
        listing(country=None)
    with pytest.raises(ValueError, match="currency"):
        listing(currency=None)


def test_listing_rejects_mutable_depositary_ratio():
    with pytest.raises(ValueError, match="depositary ratio"):
        listing(underlying_listing_key="NYSE:EXB", depositary_ratio=[1, 2])


def test_issuer_requires_typed_immutable_listings_and_aliases():
    with pytest.raises(TypeError, match="tuple of Listing"):
        Issuer("issuer-1", "Example Bio", "US", listings=[listing()])
    with pytest.raises(TypeError, match="tuple of Listing"):
        Issuer("issuer-1", "Example Bio", "US", listings=(object(),))
    with pytest.raises(ValueError, match="aliases"):
        Issuer("issuer-1", "Example Bio", "US", aliases=(None,))


def test_issuer_rejects_non_string_identity_fields():
    with pytest.raises(ValueError, match="stable issuer ID"):
        Issuer(None, "Example Bio", "US")
    with pytest.raises(ValueError, match="legal issuer name"):
        Issuer("issuer-1", None, "US")



@pytest.mark.parametrize("value", [None, 0, 1, "true"])
def test_listing_primary_flag_must_be_boolean(value):
    with pytest.raises(ValueError, match="is_primary"):
        listing(is_primary=value)
