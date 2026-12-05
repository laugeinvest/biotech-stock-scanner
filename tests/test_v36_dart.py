from datetime import datetime, timezone
import pytest
from v36.dart import normalize_dart_corporations, build_dart_issuer_batch

def row(**overrides):
    data={"corp_code":"00123456","corp_name":"Example Bio Co","stock_code":"123456","modify_date":"20261201"}
    data.update(overrides)
    return data

def test_normalizes_dart_corporation_and_stock_code_lead():
    leads=normalize_dart_corporations({"status":"000","list":[row()]})
    assert len(leads)==1
    assert leads[0].corp_code=="00123456"
    assert leads[0].stock_code=="123456"

def test_invalid_corporation_rows_are_skipped_and_invalid_stock_code_not_promoted():
    leads=normalize_dart_corporations({"list":[row(corp_code="bad"),row(stock_code="123"),row(corp_name="") ]})
    assert len(leads)==1
    assert leads[0].stock_code is None

def test_api_error_status_is_rejected():
    with pytest.raises(ValueError):
        normalize_dart_corporations({"status":"010","message":"invalid key","list":[]})

def test_builds_korean_issuer_discovery_batch_without_inventing_exchange():
    leads=normalize_dart_corporations({"list":[row()]})
    batch=build_dart_issuer_batch(leads,datetime(2026,12,5,tzinfo=timezone.utc))
    assert batch.market=="KR"
    assert batch.issuers[0].issuer_id=="dart:00123456"
    assert batch.issuers[0].listings==()
    assert any("unlisted" in warning for warning in batch.warnings)

def test_conflicting_corporation_names_are_excluded():
    leads=normalize_dart_corporations({"list":[row(),row(corp_name="Conflicting Bio")]})
    batch=build_dart_issuer_batch(leads)
    assert batch.issuers==()
    assert any("Conflicting" in warning for warning in batch.warnings)


def test_conflicted_code_is_not_reintroduced_by_later_duplicate():
    leads=normalize_dart_corporations({"list":[row(),row(corp_name="Conflicting Bio"),row(corp_name="Example Bio Co")]})
    batch=build_dart_issuer_batch(leads)
    assert batch.issuers==()

def test_dart_leads_emit_typed_corporation_identifier():
    from v36.dart import dart_identifiers
    leads=normalize_dart_corporations({"list":[row()]})
    records=dart_identifiers(leads)
    assert len(records)==1
    assert records[0].namespace=="DART_CORP"
    assert records[0].value=="00123456"
