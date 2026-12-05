from datetime import datetime, timezone
from v36.listing_directory import ListingDirectoryRecord, build_listing_directory_batch

def record(**overrides):
    data={"issuer_source_id":"company-001","legal_name":"Example Bio Ltd","ticker":"EXB",
          "exchange_mic":"XASX","country":"AU","currency":"AUD",
          "source_url":"https://www.asx.com.au/listed-companies/company-directory","is_primary":True}
    data.update(overrides)
    return ListingDirectoryRecord(**data)

def test_builds_asx_style_listing_batch_from_source_stable_key():
    batch=build_listing_directory_batch((record(),),"ASX directory","AU","https://www.asx.com.au/listed-companies/company-directory",
        datetime(2026,12,5,tzinfo=timezone.utc))
    assert batch.market=="AU"
    assert batch.issuers[0].issuer_id=="directory:AU:company-001"
    assert batch.issuers[0].listings[0].ticker=="EXB"
    assert batch.issuers[0].domicile=="ZZ"

def test_multiple_listings_require_exactly_one_primary():
    rows=(record(),record(ticker="EXB.A",exchange_mic="XOTC",is_primary=False))
    batch=build_listing_directory_batch(rows,"Example directory","AU","https://example.org/directory")
    assert len(batch.issuers)==1
    assert len(batch.issuers[0].listings)==2

def test_missing_primary_listing_excludes_issuer():
    batch=build_listing_directory_batch((record(is_primary=False),),"Example directory","AU","https://example.org/directory")
    assert batch.issuers==()
    assert any("primary listing" in warning for warning in batch.warnings)

def test_conflicting_names_for_same_source_id_exclude_issuer():
    batch=build_listing_directory_batch((record(),record(legal_name="Other Bio Ltd",ticker="OTH",is_primary=False)),
        "Example directory","AU","https://example.org/directory")
    assert batch.issuers==()
    assert any("Conflicting legal names" in warning for warning in batch.warnings)

def test_invalid_row_is_skipped():
    batch=build_listing_directory_batch((record(currency="BAD"),),"Example directory","AU","https://example.org/directory")
    assert batch.issuers==()
    assert batch.warnings


def test_listing_directory_emits_typed_isin_identifier_when_present():
    from v36.listing_directory import listing_directory_identifiers
    row=record(isin="AU000000EXB1")
    identifiers=listing_directory_identifiers((row,),"AU")
    assert len(identifiers)==1
    assert identifiers[0].namespace=="ISIN"
    assert identifiers[0].issuer_id=="directory:AU:company-001"

def test_listing_directory_does_not_invent_isin():
    from v36.listing_directory import listing_directory_identifiers
    assert listing_directory_identifiers((record(),),"AU")==()
