from datetime import datetime, timezone

import pytest

from v36.adapters import AdapterBatch
from v36.issuers import Issuer


NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)


def test_adapter_batch_accepts_typed_issuer_and_https_source():
    batch = AdapterBatch(
        "Official Registry", "US", NOW, "https://registry.example",
        (Issuer("issuer-1", "Example Bio", "US"),),
    )
    assert batch.issuers[0].issuer_id == "issuer-1"


@pytest.mark.parametrize("source_url", [
    "http://registry.example", "",
    None,
])
def test_adapter_batch_rejects_non_https_source_url(source_url):
    with pytest.raises(ValueError, match="HTTPS"):
        AdapterBatch("Official Registry", "US", NOW, source_url, ())


def test_adapter_batch_rejects_naive_or_non_datetime_retrieval_time():
    with pytest.raises(ValueError, match="timezone-aware"):
        AdapterBatch("Official Registry", "US", datetime(2026, 12, 5),
                     "https://registry.example", ())
    with pytest.raises(ValueError, match="timezone-aware"):
        AdapterBatch("Official Registry", "US", "2026-12-05",
                     "https://registry.example", ())


def test_adapter_batch_rejects_untyped_issuers_and_warnings():
    with pytest.raises(TypeError, match="Issuer records"):
        AdapterBatch("Official Registry", "US", NOW,
                     "https://registry.example", (object(),))
    with pytest.raises(TypeError, match="tuple of strings"):
        AdapterBatch("Official Registry", "US", NOW,
                     "https://registry.example", (), ["warning"])
