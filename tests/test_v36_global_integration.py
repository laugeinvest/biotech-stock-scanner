from datetime import datetime,timezone
from v36.edinet import normalize_edinet_documents,build_edinet_issuer_batch,edinet_identifiers
from v36.dart import normalize_dart_corporations,build_dart_issuer_batch,dart_identifiers
from v36.issuer_identifiers import IssuerIdentifierRegistry
from v36.identity_ingest import ingest_batch_identity
from v36.universe import build_global_universe

def test_japan_and_korea_source_batches_build_distinct_global_issuer_records():
    edinet=normalize_edinet_documents({"results":[{
        "docID":"S100JP","edinetCode":"E12345","JCN":"1234567890123",
        "filerName":"Example Bio","docTypeCode":"120"}]})
    dart=normalize_dart_corporations({"list":[{
        "corp_code":"00123456","corp_name":"Example Bio","stock_code":"123456"}]})
    jp_batch=build_edinet_issuer_batch(edinet,datetime(2026,12,5,tzinfo=timezone.utc))
    kr_batch=build_dart_issuer_batch(dart,datetime(2026,12,5,tzinfo=timezone.utc))
    registry=IssuerIdentifierRegistry()
    ingest_batch_identity(jp_batch,edinet_identifiers(edinet),registry)
    ingest_batch_identity(kr_batch,dart_identifiers(dart),registry)
    snapshot=build_global_universe((jp_batch,kr_batch))
    assert len(snapshot.issuers)==2
    assert {issuer.domicile for issuer in snapshot.issuers}=={"JP","KR"}
    assert registry.owner("JCN","1234567890123")=="jcn:1234567890123"
    assert registry.owner("DART_CORP","00123456")=="dart:00123456"


def test_conflicting_cross_source_identity_is_quarantined_in_coverage():
    from v36.adapters import AdapterBatch
    from v36.issuers import Issuer
    stamp=datetime(2026,12,5,tzinfo=timezone.utc)
    first=AdapterBatch("Source A","US",stamp,"https://a.example",(Issuer("shared-id","Example Bio","US"),))
    second=AdapterBatch("Source B","CA",stamp,"https://b.example",(Issuer("shared-id","Different Bio","CA"),))
    snapshot=build_global_universe((first,second))
    assert snapshot.issuers==()
    assert snapshot.quarantined_issuer_ids==("shared-id",)
    assert [(item.accepted_issuers,item.rejected_records,item.state) for item in snapshot.source_coverage]==[
        (0,1,"PARTIAL"),(0,1,"PARTIAL")]
