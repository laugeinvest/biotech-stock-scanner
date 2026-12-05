import pytest
from datetime import datetime, timezone
from v36.issuers import Issuer
from v36.adapters import AdapterBatch, validate_batch_scope

def batch(market="US", retrieved_at=None):
    return AdapterBatch("example exchange", market,
        retrieved_at or datetime(2026,12,5,tzinfo=timezone.utc),
        "https://example.org/issuers",
        (Issuer("issuer-1","Example Bio","US"),))

def test_adapter_batch_requires_timezone_aware_retrieval_time():
    with pytest.raises(ValueError):
        batch(retrieved_at=datetime(2026,12,5))

def test_adapter_batch_rejects_duplicate_issuer_ids():
    issuer=Issuer("issuer-1","Example Bio","US")
    with pytest.raises(ValueError):
        AdapterBatch("example","US",datetime(2026,12,5,tzinfo=timezone.utc),
                     "https://example.org",(issuer,issuer))

def test_adapter_batch_market_scope_is_checked():
    with pytest.raises(ValueError):
        validate_batch_scope(batch("AU"),"US")

def test_valid_batch_passes_scope():
    result=validate_batch_scope(batch(),"US")
    assert result.source_name == "example exchange"
