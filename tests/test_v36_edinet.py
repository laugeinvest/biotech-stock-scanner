from datetime import datetime, timezone
import pytest
from v36.edinet import normalize_edinet_documents, build_edinet_issuer_batch

def row(**overrides):
    data={"docID":"S100TEST","edinetCode":"E12345","JCN":"1234567890123","secCode":"12340",
          "filerName":"Example Bio KK","docTypeCode":"120","docDescription":"Annual securities report",
          "期間（自）":"2025-04-01","期間（至）":"2026-03-31","xbrlFlag":"1"}
    data.update(overrides)
    return data

def test_normalizes_official_document_metadata_with_provenance():
    leads=normalize_edinet_documents({"metadata":{"status":"200"},"results":[row()]})
    assert len(leads)==1
    assert leads[0].edinet_code=="E12345"
    assert leads[0].corporate_number=="1234567890123"
    assert leads[0].xbrl_available is True
    assert leads[0].source_url.endswith("/S100TEST")

def test_ignores_non_relevant_document_types_and_malformed_rows():
    leads=normalize_edinet_documents({"results":[row(docTypeCode="010"),None,row(docID="")]})
    assert leads==()

def test_rejects_api_error_status():
    with pytest.raises(ValueError):
        normalize_edinet_documents({"metadata":{"status":"500","message":"error"}})

def test_builds_japan_issuer_candidates_without_claiming_listed_status():
    leads=normalize_edinet_documents({"results":[row(),row(docID="S100NEXT",filerName="Example Bio KK")]})
    batch=build_edinet_issuer_batch(leads,datetime(2026,12,5,tzinfo=timezone.utc))
    assert batch.market=="JP"
    assert len(batch.issuers)==1
    assert batch.issuers[0].issuer_id=="jcn:1234567890123"
    assert batch.issuers[0].listings==()
    assert any("not necessarily" in warning for warning in batch.warnings)

def test_corporate_number_is_fallback_but_does_not_merge_with_edinet_code():
    leads=normalize_edinet_documents({"results":[row(),row(edinetCode=None,docID="S100OTHER",filerName="Other Bio")]})
    batch=build_edinet_issuer_batch(leads)
    assert {issuer.issuer_id for issuer in batch.issuers}=={"jcn:1234567890123"}

def test_invalid_identifiers_are_not_promoted_to_stable_identity():
    leads=normalize_edinet_documents({"results":[row(edinetCode="BAD",JCN="123",filerName="Unknown") ]})
    batch=build_edinet_issuer_batch(leads)
    assert batch.issuers==()
    assert any("Unmatched" in warning for warning in batch.warnings)

def test_edinet_leads_emit_typed_identity_provenance():
    from v36.edinet import edinet_identifiers
    leads=normalize_edinet_documents({"results":[row()]})
    records=edinet_identifiers(leads)
    assert {item.namespace for item in records}=={"EDINET","JCN"}
    assert all(item.verified and item.source_url.startswith("https://") for item in records)


def test_same_japanese_legal_entity_does_not_split_when_edinet_code_missing_on_one_record():
    leads=normalize_edinet_documents({"results":[row(),row(edinetCode=None,docID="S100OTHER")]})
    batch=build_edinet_issuer_batch(leads)
    assert len(batch.issuers)==1
    assert batch.issuers[0].issuer_id=="jcn:1234567890123"
    from v36.edinet import edinet_identifiers
    records=edinet_identifiers(leads)
    assert {item.issuer_id for item in records}=={"jcn:1234567890123"}


def test_conflicting_names_for_same_corporate_number_are_excluded():
    leads=normalize_edinet_documents({"results":[row(),row(filerName="Different Legal Name")]})
    batch=build_edinet_issuer_batch(leads)
    assert batch.issuers==()
    assert any("Conflicting EDINET" in warning for warning in batch.warnings)

def test_conflicting_edinet_code_is_not_assigned_to_multiple_jcn_owners():
    from v36.edinet import edinet_identifiers
    leads=normalize_edinet_documents({"results":[row(),row(JCN="9999999999999",docID="S100OTHER")]})
    records=edinet_identifiers(leads)
    assert not any(item.namespace=="EDINET" for item in records)
