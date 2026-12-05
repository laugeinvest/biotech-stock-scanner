import json
from decimal import Decimal
import pytest
from v36.sec_xbrl import SecCompanyFactsClient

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
    return SecCompanyFactsClient("V36 test contact test@example.org",opener=opener),seen

def test_companyfacts_extracts_periods_and_preserves_provenance():
    payload={"facts":{"us-gaap":{"CashAndCashEquivalentsAtCarryingValue":{
      "label":"Cash and cash equivalents","units":{"USD":[
       {"val":123.4,"end":"2026-09-30","form":"10-Q","filed":"2026-11-01","accn":"0001-26-000001","frame":"CY2026Q3"}]}}}}}
    client,seen=make_client(payload)
    facts=client.fetch("123")
    assert len(facts)==1
    assert facts[0].value==Decimal("123.4")
    assert facts[0].unit=="USD"
    assert facts[0].end=="2026-09-30"
    assert facts[0].accession_number=="0001-26-000001"
    assert "CIK0000000123.json" in seen[0][0]

def test_companyfacts_rejects_invalid_cik():
    client,_=make_client({})
    with pytest.raises(ValueError): client.fetch("x")

def test_companyfacts_skips_invalid_fact_values():
    client,_=make_client({"facts":{"us-gaap":{"Bad":{"units":{"USD":[{"val":"NaN","end":"2026-01-01"}]}}}}})
    assert client.fetch(123)==()
