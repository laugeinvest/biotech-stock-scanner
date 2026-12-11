import json
from decimal import Decimal
import pytest
from v36.sec_xbrl import SecCompanyFactsClient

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



@pytest.mark.parametrize("payload", [{}, {"facts": []}, {"facts": None}])
def test_companyfacts_rejects_missing_or_malformed_facts_object(payload):
    client,_=make_client(payload)
    with pytest.raises(ValueError,match="facts object"):
        client.fetch("123")


def test_companyfacts_fact_model_rejects_invalid_cik_and_dates():
    from datetime import datetime, timezone
    from v36.sec_xbrl import SecXbrlFact

    values=dict(
        cik="0000000123",taxonomy="us-gaap",concept="Cash",
        label="Cash",value=Decimal("100"),unit="USD",
        start=None,end="2026-09-30",form="10-Q",filed="2026-11-01",
        accession_number="0001-26-000001",frame="CY2026Q3",
        source_url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000000123.json",
        retrieved_at=datetime(2026,12,5,tzinfo=timezone.utc),
    )
    assert SecXbrlFact(**values).cik=="0000000123"
    with pytest.raises(ValueError,match="CIK"):
        SecXbrlFact(**{**values,"cik":"12A"})
    with pytest.raises(ValueError,match="dates"):
        SecXbrlFact(**{**values,"end":"not-a-date"})



@pytest.mark.parametrize("details", [
    {"label":"Cash","units":[]},
    {"label":"Cash","units":{"USD":{}}},
])
def test_companyfacts_rejects_malformed_nested_units(details):
    client,_=make_client({"facts":{"us-gaap":{"Cash":details}}})
    with pytest.raises(ValueError,match="units|observations"):
        client.fetch("123")


def test_companyfacts_rejects_non_object_observation_rows():
    client,_=make_client({
        "facts":{"us-gaap":{"Cash":{"units":{"USD":[None]}}}}
    })
    with pytest.raises(ValueError,match="observation"):
        client.fetch("123")
