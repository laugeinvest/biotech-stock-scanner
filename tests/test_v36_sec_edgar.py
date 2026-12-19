import json
import pytest
from v36.sec_edgar import SecEdgarAdapter, COMPANY_TICKERS_URL

class FakeResponse:
    def __init__(self, payload):
        self.payload=payload
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self, size=-1):
        data = json.dumps(self.payload).encode()
        return data if size is None or size < 0 else data[:size]

def adapter(payload):
    seen=[]
    def opener(request, timeout=0):
        seen.append((request.full_url, request.get_header("User-agent"), timeout))
        return FakeResponse(payload)
    return SecEdgarAdapter("V36 test contact test@example.org", opener=opener), seen

def test_sec_adapter_requires_declared_contact_user_agent():
    with pytest.raises(ValueError):
        SecEdgarAdapter("")

def test_sec_adapter_groups_multiple_listings_by_cik_and_marks_one_primary():
    payload={"0":{"cik":123,"name":"Example Bio Inc","ticker":"EXB","exchange":"Nasdaq"},
             "1":{"cik":123,"name":"Example Bio Inc","ticker":"EXBA","exchange":"NYSE"}}
    client, seen=adapter(payload)
    batch=client.fetch_issuers()
    assert len(batch.issuers)==1
    issuer=batch.issuers[0]
    assert issuer.issuer_id=="sec-cik-0000000123"
    assert len(issuer.listings)==2
    assert sum(x.is_primary for x in issuer.listings)==1
    assert issuer.domicile=="ZZ"
    assert seen[0][0]==COMPANY_TICKERS_URL
    assert "test@example.org" in seen[0][1]

def test_sec_adapter_skips_malformed_rows_and_keeps_warning():
    client,_=adapter({"0":{"cik":"bad","name":"Broken","ticker":"X","exchange":"NASDAQ"}})
    batch=client.fetch_issuers()
    assert batch.issuers==()
    assert any("invalid CIK" in warning for warning in batch.warnings)

def test_sec_adapter_accepts_sec_columnar_data_shape():
    client,_=adapter({"fields":["cik","name","ticker","exchange"],
                      "data":[[321,"Test Oncology","TOX","Nasdaq"]]})
    batch=client.fetch_issuers()
    assert batch.issuers[0].legal_name=="Test Oncology"

def test_sec_adapter_refuses_rate_limit_below_sec_ceiling():
    with pytest.raises(ValueError):
        SecEdgarAdapter("V36 test test@example.org", min_interval=0.01)


def test_sec_adapter_aggregates_skipped_row_warnings_without_per_row_noise():
    payload = {
        "0": {"cik": "bad", "name": "Broken A", "ticker": "A", "exchange": "NASDAQ"},
        "1": {"cik": "also-bad", "name": "Broken B", "ticker": "B", "exchange": "NASDAQ"},
        "2": {"cik": 123, "name": "Missing exchange", "ticker": "C", "exchange": ""},
        "3": {"unexpected": "shape"},
    }
    client, _ = adapter(payload)

    batch = client.fetch_issuers()

    assert batch.issuers == ()
    assert "Skipped 2 SEC row(s) with invalid CIK" in batch.warnings
    assert "Skipped 1 SEC row(s) with missing CIK, name, ticker or exchange" in batch.warnings
    assert "Skipped 1 SEC row(s) with malformed rows" in batch.warnings
    assert len(batch.warnings) == 5
