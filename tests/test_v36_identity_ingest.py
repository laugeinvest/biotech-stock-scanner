import pytest
from datetime import datetime,timezone
from v36.adapters import AdapterBatch
from v36.issuers import Issuer
from v36.issuer_identifiers import IssuerIdentifier,IssuerIdentifierRegistry
from v36.identity_ingest import ingest_batch_identity

def batch():
    issuer=Issuer("jcn:1234567890123","Example Bio","JP")
    return AdapterBatch("EDINET","JP",datetime(2026,12,5,tzinfo=timezone.utc),
        "https://api.edinet-fsa.go.jp/api/v2/documents.json",(issuer,))

def identifier(issuer="jcn:1234567890123",namespace="JCN",value="1234567890123"):
    return IssuerIdentifier(issuer,namespace,value,"https://api.edinet-fsa.go.jp/api/v2/documents/S100",True)

def test_ingests_adapter_batch_and_identifiers_atomically():
    registry=IssuerIdentifierRegistry()
    result=ingest_batch_identity(batch(),(identifier(),),registry)
    assert result.issuer_count==1
    assert result.identifier_count==1
    assert registry.owner("JCN","1234567890123")=="jcn:1234567890123"

def test_rejects_identifier_for_issuer_outside_batch():
    registry=IssuerIdentifierRegistry()
    with pytest.raises(ValueError):
        ingest_batch_identity(batch(),(identifier("other","DART_CORP","00123456"),),registry)
    assert len(registry)==0

def test_identifier_conflict_does_not_partially_write_batch():
    registry=IssuerIdentifierRegistry()
    registry.register(identifier("existing","JCN","1234567890123"))
    with pytest.raises(ValueError):
        ingest_batch_identity(batch(),(identifier(),),registry)
    assert len(registry)==1

def test_missing_identifiers_are_reported_not_invented():
    result=ingest_batch_identity(batch(),(),IssuerIdentifierRegistry())
    assert result.identifier_count==0
    assert any("no additional typed identifier" in warning for warning in result.warnings)
