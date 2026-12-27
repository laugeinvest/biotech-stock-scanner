import json
import pytest
from v36.sec_submissions import SecSubmissionsClient
class FakeResponse:
    def __init__(self,payload): self.payload=payload
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self, size=-1):
        data = json.dumps(self.payload).encode()
        return data if size is None or size < 0 else data[:size]
def make_client(payload):
    seen=[]
    def opener(request,timeout=0):
        seen.append((request.full_url,request.get_header("User-agent")))
        return FakeResponse(payload)
    return SecSubmissionsClient("V36 test contact test@example.org",opener=opener),seen
def test_submissions_normalizes_cik_and_builds_filing_url():
    payload={"name":"Example Bio","formerNames":[{"name":"Old Example"}],"exchanges":["Nasdaq"],"tickers":["EXB"],"sic":"2836","sicDescription":"Biological Products",
      "filings":{"recent":{"accessionNumber":["0001234567-26-000001"],"form":["10-Q"],"filingDate":["2026-11-01"],"primaryDocument":["report.htm"]}}}
    client,seen=make_client(payload); result=client.fetch("1234567")
    assert result.cik=="0001234567" and result.former_names==("Old Example",)
    assert result.sic=="2836" and result.sic_description=="Biological Products"
    assert result.recent_filings[0].primary_doc_url.endswith("/1234567/000123456726000001/report.htm")
    assert "CIK0001234567.json" in seen[0][0]
def test_older_history_shard_references_are_preserved_but_not_fetched():
    payload={"name":"Example","filings":{"recent":{},"files":[
        {"name":"CIK0001234567-submissions-001.json","filingCount":42,"filingFrom":"2010-01-01","filingTo":"2015-12-31"},
        {"name":"../../evil.json","filingCount":9,"filingFrom":"x","filingTo":"y"},
        {"name":"CIK0001234567-submissions-002.json","filingCount":-1}]}}
    result,_=make_client(payload)[0].fetch(1234567),None
    assert len(result.older_history_files)==1
    shard=result.older_history_files[0]
    assert shard.filing_count==42 and shard.filing_from=="2010-01-01"
    assert shard.source_url=="https://data.sec.gov/submissions/CIK0001234567-submissions-001.json"
def test_invalid_accession_is_rejected():
    payload={"filings":{"recent":{"accessionNumber":["bad-accession"],"form":["10-Q"],"filingDate":["2026-11-01"],"primaryDocument":["report.htm"]}}}
    with pytest.raises(ValueError, match="Invalid SEC accession number"):
        make_client(payload)[0].fetch(1234567)


def test_path_traversal_document_is_skipped_and_counted():
    payload={"filings":{"recent":{"accessionNumber":["0001234567-26-000001"],"form":["10-Q"],"filingDate":["2026-11-01"],"primaryDocument":["../secret"]}}}
    result=make_client(payload)[0].fetch(1234567)
    assert result.recent_filings == ()
    assert result.skipped_primary_documents == 1
def test_invalid_cik_rejected_before_network():
    client,_=make_client({})
    with pytest.raises(ValueError): client.fetch("not-a-cik")
def test_inconsistent_recent_columns_rejected():
    client,_=make_client({"name":"Example","filings":{"recent":{"accessionNumber":["a"],"form":["10-Q"],"filingDate":[],"primaryDocument":["x.htm"]}}})
    with pytest.raises(ValueError): client.fetch(123)
def test_empty_recent_filings_is_valid():
    client,_=make_client({"name":"Example","filings":{"recent":{}}})
    assert client.fetch(123).recent_filings==()
def test_submissions_client_rejects_too_fast_interval():
    with pytest.raises(ValueError): SecSubmissionsClient("V36 test test@example.org",min_interval=0.01)

def test_fetch_history_shard_parses_filing_rows_and_builds_urls():
    payload={"accessionNumber":["0001234567-20-000099"],"form":["10-K"],"filingDate":["2020-03-01"],"primaryDocument":["annual.htm"]}
    calls=[]
    def opener(request,timeout=0):
        calls.append(request.full_url)
        class Response:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self, size=-1):
                data = json.dumps(payload).encode()
                return data if size is None or size < 0 else data[:size]
        return Response()
    client=SecSubmissionsClient("V36 test contact test@example.org",opener=opener)
    from v36.sec_submissions import SecHistoryFile
    shard=SecHistoryFile("CIK0001234567-submissions-001.json",1,"2020-01-01","2020-12-31","https://data.sec.gov/submissions/CIK0001234567-submissions-001.json")
    result=client.fetch_history_file(1234567,shard)
    assert len(result.filings)==1 and result.filings[0].form=="10-K"
    assert result.filings[0].primary_doc_url.endswith("/1234567/000123456720000099/annual.htm")
    assert result.skipped_primary_documents == 0
    assert calls==[shard.source_url]


def test_fetch_history_shard_skips_unsafe_document_and_keeps_valid_sibling():
    payload={
        "accessionNumber":["0001234567-20-000099","0001234567-20-000100"],
        "form":["10-K","8-K"],
        "filingDate":["2020-03-01","2020-03-02"],
        "primaryDocument":["../unsafe.htm","valid report (final).htm"],
    }
    def opener(request,timeout=0):
        class Response:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self,size=-1):
                data=json.dumps(payload).encode()
                return data if size is None or size<0 else data[:size]
        return Response()
    client=SecSubmissionsClient("V36 test contact test@example.org",opener=opener)
    from v36.sec_submissions import SecHistoryFile
    shard=SecHistoryFile("CIK0001234567-submissions-001.json",2,"2020-01-01","2020-12-31","https://data.sec.gov/submissions/CIK0001234567-submissions-001.json")
    result=client.fetch_history_file(1234567,shard)
    assert len(result.filings)==1
    assert result.filings[0].form=="8-K"
    assert result.filings[0].primary_document=="valid report (final).htm"
    assert result.skipped_primary_documents==1

def test_fetch_history_shard_rejects_foreign_cik_and_forged_url():
    from v36.sec_submissions import SecHistoryFile
    client=SecSubmissionsClient("V36 test contact test@example.org",opener=lambda *a,**k:None)
    shard=SecHistoryFile("CIK0001234567-submissions-001.json",1,"","", "https://attacker.example/file.json")
    with pytest.raises(ValueError):
        client.fetch_history_file(1234567,shard)


def test_primary_document_filename_with_spaces_and_punctuation_is_encoded():
    payload={"filings":{"recent":{
        "accessionNumber":["0001234567-26-000001"],
        "form":["8-K"],
        "filingDate":["2026-12-01"],
        "primaryDocument":["annual report (final).htm"],
    }}}
    result=make_client(payload)[0].fetch(1234567)
    assert result.recent_filings[0].primary_doc_url.endswith(
        "/000123456726000001/annual%20report%20%28final%29.htm"
    )


@pytest.mark.parametrize("document", ["../secret", r"..\\secret", "bad\\x00name", "bad\\nname"])
def test_primary_document_rejects_path_separators_and_control_characters(document):
    payload={"filings":{"recent":{
        "accessionNumber":["0001234567-26-000001"],
        "form":["8-K"],
        "filingDate":["2026-12-01"],
        "primaryDocument":[document],
    }}}
    result = make_client(payload)[0].fetch(1234567)
    assert result.recent_filings == ()
    assert result.skipped_primary_documents == 1



def test_invalid_primary_document_row_is_skipped_without_losing_valid_sibling():
    payload={"filings":{"recent":{
        "accessionNumber":["0001234567-26-000001","0001234567-26-000002"],
        "form":["10-Q","8-K"],
        "filingDate":["2026-11-01","2026-11-02"],
        "primaryDocument":["../unsafe.htm","valid report (final).htm"],
    }}}
    result=make_client(payload)[0].fetch(1234567)
    assert len(result.recent_filings)==1
    assert result.recent_filings[0].form=="8-K"
    assert result.recent_filings[0].primary_document=="valid report (final).htm"
    assert result.skipped_primary_documents==1



def test_fetch_history_shard_rejects_inconsistent_columns_before_parsing():
    payload = {
        "accessionNumber": ["0001234567-20-000099", "0001234567-20-000100"],
        "form": ["10-K"],
        "filingDate": ["2020-03-01", "2020-03-02"],
        "primaryDocument": ["annual.htm", "quarter.htm"],
    }

    def opener(request, timeout=0):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, size=-1):
                data = json.dumps(payload).encode()
                return data if size is None or size < 0 else data[:size]

        return Response()

    from v36.sec_submissions import SecHistoryFile

    client = SecSubmissionsClient("V36 test contact test@example.org", opener=opener)
    shard = SecHistoryFile(
        "CIK0001234567-submissions-001.json",
        2,
        "2020-01-01",
        "2020-12-31",
        "https://data.sec.gov/submissions/CIK0001234567-submissions-001.json",
    )
    with pytest.raises(ValueError, match="inconsistent lengths"):
        client.fetch_history_file(1234567, shard)


def test_fetch_primary_document_uses_validated_filing_identity_and_returns_bytes():
    from v36.sec_submissions import SecFiling
    calls = []
    def opener(request, timeout=0):
        calls.append((request.full_url, timeout, request.get_header("User-agent")))
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size=-1):
                payload = b"<html>product pipeline evidence</html>"
                return payload if size is None or size < 0 else payload[:size]
        return Response()
    client = SecSubmissionsClient(
        "V36 test contact test@example.org", opener=opener, min_interval=0.1
    )
    filing = SecFiling(
        cik="0001234567",
        accession_number="0001234567-26-000001",
        form="10-Q",
        filing_date="2026-11-01",
        primary_document="report.htm",
        primary_doc_url=(
            "https://www.sec.gov/Archives/edgar/data/1234567/"
            "000123456726000001/report.htm"
        ),
    )
    assert client.fetch_primary_document(filing) == b"<html>product pipeline evidence</html>"
    assert calls == [(
        filing.primary_doc_url, 30, "V36 test contact test@example.org"
    )]


def test_fetch_primary_document_rejects_forged_url_before_network():
    from v36.sec_submissions import SecFiling
    calls = []
    client = SecSubmissionsClient(
        "V36 test contact test@example.org",
        opener=lambda request, timeout=0: calls.append(request.full_url),
        min_interval=0.1,
    )
    filing = SecFiling(
        cik="0001234567",
        accession_number="0001234567-26-000001",
        form="10-Q",
        filing_date="2026-11-01",
        primary_document="report.htm",
        primary_doc_url="https://www.sec.gov/Archives/edgar/data/999/forged.htm",
    )
    with pytest.raises(ValueError, match="does not match filing identity"):
        client.fetch_primary_document(filing)
    assert calls == []


def test_fetch_primary_document_rejects_non_filing_input():
    client = SecSubmissionsClient(
        "V36 test contact test@example.org",
        opener=lambda *args, **kwargs: None,
        min_interval=0.1,
    )
    with pytest.raises(TypeError, match="SecFiling"):
        client.fetch_primary_document(object())


def test_fetch_primary_document_accepts_accession_from_filing_agent_cik():
    from v36.sec_submissions import SecFiling
    calls = []
    def opener(request, timeout=0):
        calls.append((request.full_url, timeout, request.get_header("User-agent")))
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self, size=-1):
                payload = b"<html>issuer filing submitted by filing agent</html>"
                return payload if size is None or size < 0 else payload[:size]
        return Response()
    client = SecSubmissionsClient(
        "V36 test contact test@example.org", opener=opener, min_interval=0.1
    )
    # SEC documents that the accession prefix identifies the submitting login
    # CIK, which may be a third-party filing agent rather than the issuer CIK.
    # The archive directory must remain bound to the issuer CIK from submissions.
    filing = SecFiling(
        cik="0001234567",
        accession_number="0007654321-26-000001",
        form="10-Q",
        filing_date="2026-11-01",
        primary_document="report.htm",
        primary_doc_url=(
            "https://www.sec.gov/Archives/edgar/data/1234567/"
            "000765432126000001/report.htm"
        ),
    )
    assert client.fetch_primary_document(filing) == b"<html>issuer filing submitted by filing agent</html>"
    assert calls == [(
        filing.primary_doc_url, 30, "V36 test contact test@example.org"
    )]


def test_fetch_primary_document_rejects_filing_agent_cik_as_archive_issuer_path():
    from v36.sec_submissions import SecFiling
    calls = []
    client = SecSubmissionsClient(
        "V36 test contact test@example.org",
        opener=lambda request, timeout=0: calls.append(request.full_url),
        min_interval=0.1,
    )
    # The accession prefix is the filing agent CIK, but the archive directory
    # must still use the issuer CIK supplied by the validated submissions row.
    filing = SecFiling(
        cik="0001234567",
        accession_number="0007654321-26-000001",
        form="10-Q",
        filing_date="2026-11-01",
        primary_document="report.htm",
        primary_doc_url=(
            "https://www.sec.gov/Archives/edgar/data/7654321/"
            "000765432126000001/report.htm"
        ),
    )
    with pytest.raises(ValueError, match="does not match filing identity"):
        client.fetch_primary_document(filing)
    assert calls == []
