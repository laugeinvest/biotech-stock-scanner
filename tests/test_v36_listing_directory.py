import pytest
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


def test_parses_exchange_csv_with_explicit_provider_field_map():
    from v36.listing_directory import parse_listing_directory_csv
    payload=b"CompanyID,Name,Code,Market,Country,Currency,ISIN,Primary\\n001,Example Bio,EXB,XASX,AU,AUD,AU000000EXB1,yes\\n"
    mapping={"issuer_source_id":"CompanyID","legal_name":"Name","ticker":"Code",
        "exchange_mic":"Market","country":"Country","currency":"Currency","isin":"ISIN","is_primary":"Primary"}
    records=parse_listing_directory_csv(payload,mapping,"https://www.asx.com.au/directory.csv")
    assert len(records)==1
    assert records[0].ticker=="EXB"
    assert records[0].is_primary is True

def test_listing_csv_rejects_missing_required_mapping():
    from v36.listing_directory import parse_listing_directory_csv
    with pytest.raises(ValueError):
        parse_listing_directory_csv(b"Name\\nBio\\n",{"legal_name":"Name"},"https://example.org/file.csv")

def test_listing_csv_rejects_invalid_primary_flag():
    from v36.listing_directory import parse_listing_directory_csv
    mapping={"issuer_source_id":"id","legal_name":"name","ticker":"ticker","exchange_mic":"mic",
        "country":"country","currency":"currency","is_primary":"primary"}
    with pytest.raises(ValueError):
        parse_listing_directory_csv(b"id,name,ticker,mic,country,currency,primary\\n1,Bio,BIO,XASX,AU,AUD,maybe\\n",
            mapping,"https://example.org/file.csv")



def test_listing_directory_batch_reports_rejected_rows():
    batch=build_listing_directory_batch(
        (record(currency="BAD"),),
        "Example directory","AU","https://example.org/directory",
    )
    assert batch.discovered_records==1
    assert batch.rejected_records==1
    assert batch.issuers==()


def test_listing_directory_rejects_untyped_record_collections():
    with pytest.raises(TypeError,match="ListingDirectoryRecord"):
        build_listing_directory_batch(
            (object(),),"Example directory","AU","https://example.org/directory"
        )


def test_listing_directory_rejects_naive_retrieval_timestamp():
    with pytest.raises(ValueError,match="timezone-aware"):
        build_listing_directory_batch(
            (record(),),"Example directory","AU","https://example.org/directory",
            datetime(2026,12,5),
        )


def test_listing_directory_reports_all_rows_for_conflicted_issuer_key():
    batch=build_listing_directory_batch(
        (record(),record(legal_name="Other Bio Ltd",ticker="OTH",is_primary=False)),
        "Example directory","AU","https://example.org/directory",
    )
    assert batch.discovered_records==2
    assert batch.rejected_records==2



def test_listing_csv_rejects_non_string_column_mapping_and_default_type():
    from v36.listing_directory import parse_listing_directory_csv
    mapping={"issuer_source_id":None,"legal_name":"name","ticker":"ticker",
        "exchange_mic":"mic","country":"country","currency":"currency"}
    with pytest.raises(ValueError,match="column names"):
        parse_listing_directory_csv(b"id,name,ticker,mic,country,currency\\n",mapping,"https://example.org/file.csv")
    valid={"issuer_source_id":"id","legal_name":"name","ticker":"ticker",
        "exchange_mic":"mic","country":"country","currency":"currency"}
    with pytest.raises(ValueError,match="default security type"):
        parse_listing_directory_csv(
            b"id,name,ticker,mic,country,currency\n",
            valid,"https://example.org/file.csv",default_security_type=None,
        )



def test_listing_csv_rejects_duplicate_and_missing_mapped_headers():
    from v36.listing_directory import parse_listing_directory_csv
    mapping={"issuer_source_id":"id","legal_name":"name","ticker":"ticker",
        "exchange_mic":"mic","country":"country","currency":"currency"}
    with pytest.raises(ValueError,match="duplicate column headers"):
        parse_listing_directory_csv(
            b"id,name,ticker,mic,country,currency,id\\n",
            mapping,"https://example.org/directory.csv",
        )
    with pytest.raises(ValueError,match="missing mapped columns"):
        parse_listing_directory_csv(
            b"id,name,ticker,mic,country\\n",
            mapping,"https://example.org/directory.csv",
        )



def test_listing_directory_counts_all_rows_for_already_quarantined_source_key():
    rows=(
        record(),
        record(legal_name="Other Bio Ltd",ticker="OTH",is_primary=False),
        record(ticker="EXB.B",is_primary=False),
    )
    batch=build_listing_directory_batch(
        rows,"Example directory","AU","https://example.org/directory"
    )
    assert batch.discovered_records==3
    assert batch.rejected_records==3
    assert batch.issuers==()



def test_listing_identifier_builder_rejects_untyped_rows_and_blank_market():
    from v36.listing_directory import listing_directory_identifiers
    with pytest.raises(TypeError,match="ListingDirectoryRecord"):
        listing_directory_identifiers((object(),),"AU")
    with pytest.raises(ValueError,match="market"):
        listing_directory_identifiers((record(),)," ")


def test_listing_csv_rejects_payload_over_size_limit():
    from v36.listing_directory import MAX_LISTING_CSV_BYTES, parse_listing_directory_csv
    mapping={"issuer_source_id":"id","legal_name":"name","ticker":"ticker",
        "exchange_mic":"mic","country":"country","currency":"currency"}
    with pytest.raises(ValueError,match="byte limit"):
        parse_listing_directory_csv(
            b"x" * (MAX_LISTING_CSV_BYTES + 1), mapping, "https://example.org/directory.csv"
        )
