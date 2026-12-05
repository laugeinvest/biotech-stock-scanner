import json
import pytest
from v36.sec_submissions import SecSubmissionsClient
class FakeResponse:
    def __init__(self,payload): self.payload=payload
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self): return json.dumps(self.payload).encode()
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
def test_invalid_accession_and_path_traversal_document_rejected():
    for accession,document in [("bad-accession","report.htm"),("0001234567-26-000001","../secret")]:
        payload={"filings":{"recent":{"accessionNumber":[accession],"form":["10-Q"],"filingDate":["2026-11-01"],"primaryDocument":[document]}}}
        with pytest.raises(ValueError): make_client(payload)[0].fetch(1234567)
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
