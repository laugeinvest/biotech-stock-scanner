from datetime import datetime, timedelta, timezone

import pytest

from v36.adapters import AdapterBatch
from v36.source_registry import SourceDefinition, SourceRegistry
from v36.source_runner import run_source_registry


NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)


class StaticAdapter:
    def __init__(self, batch):
        self.batch = batch

    def fetch_issuers(self):
        return self.batch


def registry(batch, official_url="https://registry.example"):
    return SourceRegistry((
        SourceDefinition(
            "registry", "Official Registry", "US", True,
            timedelta(hours=24),
            adapter_factory=lambda: StaticAdapter(batch),
            official_source_url=official_url,
        ),
    ))


def batch(url="https://registry.example/issuers", retrieved_at=NOW):
    return AdapterBatch(
        "Official Registry", "US", retrieved_at, url, ()
    )


def test_source_runner_accepts_batch_from_configured_official_host():
    result = run_source_registry(registry(batch()), NOW)
    assert result.coverage[0].state == "SUCCESS"
    assert result.errors == ()


def test_source_runner_rejects_adapter_source_host_mismatch():
    result = run_source_registry(
        registry(batch("https://unrelated.example/issuers")), NOW
    )
    assert result.batches == ()
    assert result.coverage[0].state == "FAILED"
    assert "host does not match" in result.errors[0]


def test_source_runner_rejects_future_adapter_retrieval_timestamp():
    result = run_source_registry(
        registry(batch(retrieved_at=NOW + timedelta(seconds=1))), NOW
    )
    assert result.batches == ()
    assert result.coverage[0].state == "FAILED"
    assert "cannot be in the future" in result.errors[0]


@pytest.mark.parametrize("now", ["2026-12-05", None])
def test_source_runner_rejects_non_datetime_now(now):
    with pytest.raises(TypeError, match="datetime"):
        run_source_registry(registry(batch()), now)


def test_source_runner_rejects_naive_now():
    with pytest.raises(ValueError, match="timezone-aware"):
        run_source_registry(registry(batch()), datetime(2026, 12, 5))



def test_source_runner_coverage_preserves_adapter_rejected_counts():
    payload = AdapterBatch(
        "Official Registry", "US", NOW, "https://registry.example",
        (), rejected_records=3,
    )
    result = run_source_registry(registry(payload), NOW)
    row = result.coverage[0]
    assert row.discovered_records == 3
    assert row.accepted_issuers == 0
    assert row.rejected_records == 3
    assert row.state == "PARTIAL"
