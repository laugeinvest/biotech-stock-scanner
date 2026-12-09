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
    leads=normalize_edinet_documents({"results":[row(),row(edinetCode=None,docID="S100OTHER",filerName="Example Bio KK")]})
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


def test_edinet_client_fetches_document_list_with_runtime_key():
    import json
    from v36.edinet import EdinetClient
    class Response:
        def read(self,size=-1): return json.dumps({"metadata":{"status":"200"},"results":[row()]}).encode()
        def close(self): pass
    seen=[]
    def opener(request,timeout):
        seen.append((request.full_url,timeout))
        return Response()
    client=EdinetClient("runtime-secret",opener=opener)
    batch=client.fetch_batch("2026-12-01")
    assert batch.market=="JP"
    assert batch.issuers[0].issuer_id=="jcn:1234567890123"
    assert "Subscription-Key=runtime-secret" in seen[0][0]

def test_edinet_client_enforces_minimum_rate_interval():
    from v36.edinet import EdinetClient
    with pytest.raises(ValueError):
        EdinetClient("runtime-secret",min_interval_seconds=1.0)

def test_edinet_client_rejects_path_like_document_id():
    from v36.edinet import EdinetClient
    client=EdinetClient("runtime-secret",opener=lambda *a,**k:None)
    with pytest.raises(ValueError):
        client.download_document("../bad")

def test_edinet_client_downloads_valid_zip_document():
    from io import BytesIO
    from zipfile import ZipFile
    from v36.edinet import EdinetClient
    output=BytesIO()
    with ZipFile(output,"w") as archive:
        archive.writestr("report.txt","ok")
    class Response:
        def read(self,size=-1): return output.getvalue()
        def close(self): pass
    payload=EdinetClient("runtime-secret",opener=lambda *a,**k:Response()).download_document("S100TEST")
    assert payload.startswith(b"PK")

def test_edinet_client_rejects_oversized_response():
    from v36.edinet import EdinetClient
    class Response:
        def read(self,size=-1): return b"x"*100
        def close(self): pass
    client=EdinetClient("runtime-secret",opener=lambda *a,**k:Response(),max_response_bytes=10)
    with pytest.raises(ValueError):
        client.list_documents("2026-12-01")

def test_edinet_client_rejects_expanded_zip_beyond_limit():
    from io import BytesIO
    from zipfile import ZipFile
    from v36.edinet import EdinetClient
    output=BytesIO()
    with ZipFile(output,"w") as archive:
        archive.writestr("report.txt",b"x"*1000)
    class Response:
        def read(self,size=-1): return output.getvalue()
        def close(self): pass
    client=EdinetClient("runtime-secret",opener=lambda *a,**k:Response(),max_response_bytes=100)
    with pytest.raises(ValueError):
        client.download_document("S100TEST")


def test_edinet_rate_limit_is_shared_across_client_instances(monkeypatch):
    import json
    import time as time_module
    import v36.edinet as module
    times=iter([100.0,103.0,103.5])
    sleeps=[]
    monkeypatch.setattr(time_module,"monotonic",lambda:next(times))
    monkeypatch.setattr(time_module,"sleep",lambda seconds:sleeps.append(seconds))
    monkeypatch.setattr(module,"_EDINET_LAST_REQUEST",0.0)
    class Response:
        def read(self,size=-1): return json.dumps({"metadata":{"status":"200"},"results":[]}).encode()
        def close(self): pass
    first=module.EdinetClient("key-a",opener=lambda *a,**k:Response())
    second=module.EdinetClient("key-b",opener=lambda *a,**k:Response())
    first.list_documents("2026-12-01")
    second.list_documents("2026-12-01")
    assert sleeps==[0.5]

def test_reads_official_edinet_camel_case_period_fields():
    lead = normalize_edinet_documents({
        "metadata": {"status": "200"},
        "results": [row(
            periodStart="2025-04-01",
            periodEnd="2026-03-31",
        )],
    })[0]
    assert lead.period_start == "2025-04-01"
    assert lead.period_end == "2026-03-31"


def test_official_edinet_period_fields_take_precedence_over_legacy_aliases():
    lead = normalize_edinet_documents({
        "results": [row(
            periodStart="2025-04-01",
            periodEnd="2026-03-31",
            **{"期間（自）": "1900-01-01", "期間（至）": "1900-12-31"},
        )],
    })[0]
    assert lead.period_start == "2025-04-01"
    assert lead.period_end == "2026-03-31"



def test_edinet_batch_coverage_counts_conflicted_and_unmatched_filers():
    conflicted = normalize_edinet_documents({
        "results": [row(), row(filerName="Different Legal Name")]
    })
    batch = build_edinet_issuer_batch(
        conflicted, datetime(2026, 12, 5, tzinfo=timezone.utc)
    )
    assert batch.discovered_records == 2
    assert batch.rejected_records == 2
    assert batch.issuers == ()

    unmatched = normalize_edinet_documents({
        "results": [row(edinetCode="BAD", JCN="123")]
    })
    batch = build_edinet_issuer_batch(unmatched)
    assert batch.discovered_records == 1
    assert batch.rejected_records == 1


def test_edinet_batch_rejects_untyped_leads_and_naive_timestamp():
    with pytest.raises(TypeError, match="EdinetDocumentLead"):
        build_edinet_issuer_batch((object(),))
    with pytest.raises(ValueError, match="timezone-aware"):
        build_edinet_issuer_batch((), datetime(2026, 12, 5))


def test_edinet_metadata_must_be_an_object():
    with pytest.raises(ValueError, match="metadata"):
        normalize_edinet_documents({"metadata": [], "results": []})



@pytest.mark.parametrize("kwargs", [
    {"timeout": True},
    {"min_interval_seconds": float("nan")},
    {"min_interval_seconds": float("inf")},
    {"max_response_bytes": True},
    {"opener": "not-callable"},
])
def test_edinet_client_rejects_invalid_runtime_configuration(kwargs):
    from v36.edinet import EdinetClient
    with pytest.raises((TypeError, ValueError)):
        EdinetClient("runtime-secret", **kwargs)


def test_edinet_client_rejects_line_breaks_in_api_key():
    from v36.edinet import EdinetClient
    with pytest.raises(ValueError, match="line breaks"):
        EdinetClient("runtime-secret\nsecond-line")


def test_edinet_client_rejects_noncanonical_or_datetime_filing_dates():
    from datetime import date
    from v36.edinet import EdinetClient
    client = EdinetClient("runtime-secret", opener=lambda *a, **k: None)
    with pytest.raises(ValueError, match="canonical"):
        client.list_documents("20261201")
    with pytest.raises(ValueError, match="calendar date"):
        client.list_documents(datetime(2026, 12, 5))


def test_edinet_client_rejects_boolean_document_type():
    from v36.edinet import EdinetClient
    client = EdinetClient("runtime-secret", opener=lambda *a, **k: None)
    with pytest.raises(ValueError, match="document type"):
        client.download_document("S100TEST", True)



def test_edinet_client_rejects_non_object_response_metadata():
    import json
    from v36.edinet import EdinetClient
    class Response:
        def read(self,size=-1): return json.dumps({"metadata":[],"results":[]}).encode()
        def close(self): pass
    client=EdinetClient("runtime-secret",opener=lambda *a,**k:Response())
    with pytest.raises(ValueError,match="metadata must be an object"):
        client.list_documents("2026-12-01")



def test_edinet_identifier_builder_rejects_untyped_rows():
    from v36.edinet import edinet_identifiers
    with pytest.raises(TypeError,match="EdinetDocumentLead"):
        edinet_identifiers((object(),))



@pytest.fixture(autouse=True)
def _isolate_edinet_rate_limit_between_tests(monkeypatch):
    import time
    import v36.edinet as module
    monkeypatch.setattr(module, "_EDINET_LAST_REQUEST", 0.0)
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)

@pytest.mark.parametrize("doc_id", ["../S100TEST", "S100TEST?x=1", "S100/TEST", "S100 TEST"])
def test_edinet_normalizer_rejects_unsafe_document_ids(doc_id):
    leads = normalize_edinet_documents({"results": [row(docID=doc_id)]})
    assert leads == ()


def test_edinet_client_retries_transient_http_status_with_bounded_backoff(monkeypatch):
    import json
    from io import BytesIO
    from urllib.error import HTTPError
    import v36.edinet as module
    from v36.edinet import EdinetClient
    calls=[]
    delays=[]
    class Response:
        def read(self,size=-1):
            return json.dumps({"metadata":{"status":"200"},"results":[]}).encode()
        def close(self): pass
    def opener(request,timeout):
        calls.append(request.full_url)
        if len(calls)==1:
            raise HTTPError(request.full_url,503,"temporarily unavailable",{"Retry-After":"99"},BytesIO(b""))
        return Response()
    monkeypatch.setattr(module,"_EDINET_LAST_REQUEST",0.0)
    monkeypatch.setattr("time.sleep",lambda delay:delays.append(delay))
    monkeypatch.setattr("time.monotonic",lambda:1000.0)
    client=EdinetClient("runtime-secret",opener=opener,retry_attempts=2,retry_base_seconds=0.5,retry_max_seconds=2)
    assert client.list_documents("2026-12-01")["metadata"]["status"]=="200"
    assert len(calls)==2
    assert 2.0 in delays

def test_edinet_client_does_not_retry_permanent_http_errors(monkeypatch):
    from io import BytesIO
    from urllib.error import HTTPError
    from v36.edinet import EdinetClient
    calls=[]
    def opener(request,timeout):
        calls.append(1)
        raise HTTPError(request.full_url,403,"forbidden",{},BytesIO(b""))
    client=EdinetClient("runtime-secret",opener=opener,retry_attempts=3)
    with pytest.raises(HTTPError) as error:
        client.list_documents("2026-12-01")
    assert error.value.code==403
    assert len(calls)==1

@pytest.mark.parametrize("kwargs",[
    {"retry_attempts":True},
    {"retry_attempts":6},
    {"retry_base_seconds":float("nan")},
    {"retry_max_seconds":61},
    {"retry_max_seconds":0.5,"retry_base_seconds":1.0},
])
def test_edinet_client_rejects_unsafe_retry_configuration(kwargs):
    from v36.edinet import EdinetClient
    with pytest.raises(ValueError):
        EdinetClient("runtime-secret",**kwargs)


def test_edinet_client_retries_transport_timeout_with_bounded_backoff(monkeypatch):
    from urllib.error import URLError
    from v36.edinet import EdinetClient
    calls=[]
    delays=[]
    class Response:
        def read(self,size=-1):
            return b'{"metadata":{"status":"200"},"results":[]}'
        def close(self): pass
    def opener(request,timeout):
        calls.append(1)
        if len(calls)==1:
            raise URLError("temporary network failure")
        return Response()
    monkeypatch.setattr("time.sleep",lambda delay:delays.append(delay))
    client=EdinetClient("runtime-secret",opener=opener,retry_attempts=1,
                        retry_base_seconds=0.25,retry_max_seconds=1.0)
    assert client.list_documents("2026-12-01")["metadata"]["status"]=="200"
    assert len(calls)==2
    assert 0.25 in delays


def test_edinet_client_stops_after_configured_transient_retry_budget(monkeypatch):
    from urllib.error import URLError
    from v36.edinet import EdinetClient
    calls=[]
    delays=[]
    def opener(request,timeout):
        calls.append(1)
        raise URLError("still unavailable")
    monkeypatch.setattr("time.sleep",lambda delay:delays.append(delay))
    # Freeze monotonic time so the shared 3.5s service pacing is deterministic.
    monkeypatch.setattr("time.monotonic",lambda:1000.0)
    client=EdinetClient("runtime-secret",opener=opener,retry_attempts=2,
                        retry_base_seconds=0.5,retry_max_seconds=2.0)
    with pytest.raises(URLError):
        client.list_documents("2026-12-01")
    assert len(calls)==3
    # The client enforces its independent 3.5s service-wide request pacing.
    # Retry backoff values must appear in order among those pacing sleeps.
    retry_delays=[delay for delay in delays if delay < 3.5]
    assert retry_delays==[0.5,1.0]
    assert sum(delay >= 3.5 for delay in delays)==2

def test_edinet_default_opener_rejects_redirects_before_forwarding_subscription_key():
    from urllib.request import Request
    from v36.edinet import EdinetClient, _RejectEdinetRedirects

    client = EdinetClient("runtime-secret")
    bound_opener = client.opener.__self__
    assert any(isinstance(handler, _RejectEdinetRedirects) for handler in bound_opener.handlers)
    handler = _RejectEdinetRedirects()
    request = Request("https://api.edinet-fsa.go.jp/api/v2/documents.json?Subscription-Key=secret")
    assert handler.redirect_request(
        request, None, 302, "Found", {}, "https://evil.example/collect"
    ) is None

