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


def _dart_zip():
    from io import BytesIO
    from zipfile import ZipFile
    output=BytesIO()
    xml=b"""<result><list><corp_code>00123456</corp_code><corp_name>Example Bio Co</corp_name><stock_code>123456</stock_code><modify_date>20261201</modify_date></list></result>"""
    with ZipFile(output,"w") as archive:
        archive.writestr("CORPCODE.xml",xml)
    return output.getvalue()

def test_dart_client_downloads_and_parses_official_corporation_archive():
    from v36.dart import DartClient
    class Response:
        def read(self,size=-1): return _dart_zip()
        def close(self): pass
    seen=[]
    def opener(request,timeout):
        seen.append((request.full_url,timeout))
        return Response()
    leads=DartClient("runtime-secret",opener=opener).fetch_corporations()
    assert leads[0].corp_code=="00123456"
    assert "crtfc_key=runtime-secret" in seen[0][0]

def test_dart_client_requires_runtime_api_key():
    from v36.dart import DartClient
    with pytest.raises(ValueError):
        DartClient("")

def test_dart_client_rejects_non_zip_response():
    from v36.dart import DartClient
    class Response:
        def read(self,size=-1): return b"not a zip"
        def close(self): pass
    with pytest.raises(ValueError):
        DartClient("runtime-secret",opener=lambda *a,**k:Response()).fetch_corporations()

def test_dart_client_enforces_archive_size_limit():
    from v36.dart import DartClient
    class Response:
        def read(self,size=-1): return b"x"*100
        def close(self): pass
    with pytest.raises(ValueError):
        DartClient("runtime-secret",opener=lambda *a,**k:Response(),max_archive_bytes=10).fetch_corporations()


def test_dart_client_returns_standard_adapter_batch():
    from v36.dart import DartClient
    class Response:
        def read(self,size=-1): return _dart_zip()
        def close(self): pass
    batch=DartClient("runtime-secret",opener=lambda *a,**k:Response()).fetch_batch()
    assert batch.market=="KR"
    assert batch.source_name=="South Korea DART Open API"
    assert batch.issuers[0].issuer_id=="dart:00123456"

def test_dart_client_rejects_expanded_zip_beyond_limit():
    from io import BytesIO
    from zipfile import ZipFile
    from v36.dart import DartClient
    output=BytesIO()
    with ZipFile(output,"w") as archive:
        archive.writestr("CORPCODE.xml",b"x"*1000)
    class Response:
        def read(self,size=-1): return output.getvalue()
        def close(self): pass
    with pytest.raises(ValueError):
        DartClient("runtime-secret",opener=lambda *a,**k:Response(),max_archive_bytes=100).fetch_corporations()


def test_dart_client_lists_bounded_filing_metadata_with_receipt_links():
    import json
    from v36.dart import DartClient
    calls=[]
    class Response:
        def __init__(self,payload): self.payload=payload
        def read(self,size=-1): return self.payload
        def close(self): pass
    payload=json.dumps({"status":"000","total_page":1,"list":[{
        "rcept_no":"20261205000001","report_nm":"Annual Report","rcept_dt":"20261205"
    }]}).encode()
    def opener(request,timeout):
        calls.append(request.full_url)
        return Response(payload)
    rows=DartClient("secret",opener=opener).list_filings("00123456","2026-01-01","2026-12-05")
    assert rows[0]["receipt_number"]=="20261205000001"
    assert rows[0]["source_url"].endswith("rcept_no=20261205000001")
    assert "page_no=1" in calls[0]

def test_dart_filing_list_stops_on_empty_result_and_handles_no_data():
    import json
    from v36.dart import DartClient
    class Response:
        def read(self,size=-1): return json.dumps({"status":"013","list":[]}).encode()
        def close(self): pass
    rows=DartClient("secret",opener=lambda *a,**k:Response()).list_filings(
        "00123456","2026-01-01","2026-01-31")
    assert rows==()

def test_dart_filing_list_rejects_invalid_codes_dates_and_unbounded_ranges():
    from v36.dart import DartClient
    client=DartClient("secret",opener=lambda *a,**k:None)
    with pytest.raises(ValueError): client.list_filings("bad","2026-01-01","2026-01-31")
    with pytest.raises(ValueError): client.list_filings("00123456","2026-02-01","2026-01-01")
    with pytest.raises(ValueError): client.list_filings("00123456","2024-01-01","2026-01-01")


def test_dart_download_filing_document_validates_receipt_and_zip():
    from v36.dart import DartClient
    from io import BytesIO
    from zipfile import ZipFile
    output=BytesIO()
    with ZipFile(output,"w") as archive: archive.writestr("document.xml",b"<report/>")
    payload=output.getvalue()
    class Response:
        def read(self,size=-1): return payload
        def close(self): pass
    seen=[]
    client=DartClient("secret",opener=lambda request,timeout:(seen.append(request.full_url) or Response()))
    assert client.download_filing_document("20261205000001")==payload
    assert "rcept_no=20261205000001" in seen[0]
    with pytest.raises(ValueError): client.download_filing_document("../bad")



def test_dart_batch_preserves_conflicted_corporation_rejection_counts():
    leads=normalize_dart_corporations({
        "list":[row(),row(corp_name="Conflicting Bio")]
    })
    batch=build_dart_issuer_batch(
        leads,datetime(2026,12,5,tzinfo=timezone.utc)
    )
    assert batch.discovered_records==2
    assert batch.rejected_records==2
    assert batch.issuers==()


def test_dart_batch_rejects_untyped_leads_and_naive_timestamp():
    with pytest.raises(TypeError,match="DartCorporationLead"):
        build_dart_issuer_batch((object(),))
    with pytest.raises(ValueError,match="timezone-aware"):
        build_dart_issuer_batch((),datetime(2026,12,5))


@pytest.mark.parametrize("kwargs", [
    {"corp_code": None},
    {"corp_name": None},
    {"stock_code": "123"},
    {"modify_date": "2026-12-01"},
    {"source_url": "http://opendart.fss.or.kr/api/company.json"},
])
def test_dart_lead_rejects_malformed_core_fields(kwargs):
    from v36.dart import DartCorporationLead
    values=dict(
        corp_code="00123456",corp_name="Example Bio",
        stock_code="123456",modify_date="20261201",
        source_url="https://opendart.fss.or.kr/api/company.json?corp_code=00123456",
    )
    values.update(kwargs)
    with pytest.raises(ValueError):
        DartCorporationLead(**values)



@pytest.mark.parametrize("kwargs", [
    {"timeout": True},
    {"max_archive_bytes": True},
    {"opener": "not-callable"},
])
def test_dart_client_rejects_invalid_runtime_configuration(kwargs):
    from v36.dart import DartClient
    with pytest.raises((TypeError, ValueError)):
        DartClient("runtime-secret", **kwargs)


def test_dart_client_rejects_line_breaks_in_api_key():
    from v36.dart import DartClient
    with pytest.raises(ValueError, match="line breaks"):
        DartClient("runtime-secret\nsecond-line")


def test_dart_filing_list_rejects_non_object_and_invalid_page_metadata():
    import json
    from v36.dart import DartClient

    class Response:
        def __init__(self, payload): self.payload=payload
        def read(self, size=-1): return json.dumps(self.payload).encode()
        def close(self): pass

    for payload in ([], {"status":"000","total_page":"bad","list":[]}):
        client=DartClient("secret",opener=lambda *a,**k:Response(payload))
        with pytest.raises(ValueError):
            client.list_filings("00123456","2026-01-01","2026-01-31")


def test_dart_filing_list_fails_when_page_limit_would_truncate_results():
    import json
    from v36.dart import DartClient

    payload={"status":"000","total_page":2,"list":[{
        "rcept_no":"20261205000001","report_nm":"Annual Report","rcept_dt":"20261205"
    }]}
    class Response:
        def read(self,size=-1): return json.dumps(payload).encode()
        def close(self): pass

    client=DartClient("secret",opener=lambda *a,**k:Response())
    with pytest.raises(RuntimeError,match="page limit reached"):
        client.list_filings(
            "00123456","2026-01-01","2026-12-05",max_pages=1
        )


def test_dart_filing_dates_must_be_canonical():
    from v36.dart import DartClient
    client=DartClient("secret",opener=lambda *a,**k:None)
    with pytest.raises(ValueError,match="canonical"):
        client.list_filings("00123456","20260101","2026-01-31")



def test_dart_normalizer_does_not_promote_malformed_modify_date():
    leads=normalize_dart_corporations({"list":[row(modify_date="2026-12-01")]})
    assert len(leads)==1
    assert leads[0].modify_date is None


def test_dart_filing_list_rejects_missing_list_field():
    import json
    from v36.dart import DartClient
    class Response:
        def read(self,size=-1): return json.dumps({"status":"000"}).encode()
        def close(self): pass
    client=DartClient("secret",opener=lambda *a,**k:Response())
    with pytest.raises(ValueError,match="list array"):
        client.list_filings("00123456","2026-01-01","2026-01-31")



def test_dart_identifier_builder_rejects_untyped_rows():
    from v36.dart import dart_identifiers
    with pytest.raises(TypeError,match="DartCorporationLead"):
        dart_identifiers((object(),))

@pytest.mark.parametrize("source_url", [
    "https://opendart.fss.or.kr.evil.test/api/company.json",
    "https://user:secret@opendart.fss.or.kr/api/company.json",
    "http://opendart.fss.or.kr/api/company.json",
])
def test_dart_lead_rejects_noncanonical_official_source_hosts(source_url):
    from v36.dart import DartCorporationLead
    with pytest.raises(ValueError, match="official OpenDART HTTPS host"):
        DartCorporationLead(
            "00123456", "Example Bio", "123456", "20261201", source_url
        )
