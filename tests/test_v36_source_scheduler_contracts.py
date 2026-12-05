from datetime import datetime, timedelta, timezone

import pytest

from v36.adapters import AdapterBatch
from v36.source_registry import SourceDefinition, SourceRegistry
from v36.source_scheduler import run_due_sources


NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)


class Adapter:
    def fetch_issuers(self):
        return AdapterBatch("SEC EDGAR", "US", NOW, "https://www.sec.gov", ())


def registry():
    return SourceRegistry((
        SourceDefinition(
            "sec", "SEC EDGAR", "US", True, timedelta(hours=24),
            adapter_factory=Adapter,
        ),
    ))


@pytest.mark.parametrize("now", ["2026-12-05", None])
def test_scheduler_rejects_non_datetime_now(now):
    with pytest.raises(TypeError, match="datetime"):
        run_due_sources(registry(), {}, now)


def test_scheduler_rejects_naive_now():
    with pytest.raises(ValueError, match="timezone-aware"):
        run_due_sources(registry(), {}, datetime(2026, 12, 5))


def test_scheduler_rejects_non_dictionary_last_attempts():
    with pytest.raises(TypeError, match="dictionary"):
        run_due_sources(registry(), (), NOW)


def test_scheduler_rejects_unknown_source_ids_in_last_attempts():
    with pytest.raises(ValueError, match="unknown source IDs"):
        run_due_sources(registry(), {"unknown": NOW}, NOW)


def test_scheduler_rejects_non_datetime_previous_attempt():
    with pytest.raises(TypeError, match="must be a datetime"):
        run_due_sources(registry(), {"sec": "2026-12-04"}, NOW)


def test_scheduler_rejects_naive_previous_attempt():
    with pytest.raises(ValueError, match="timezone-aware"):
        run_due_sources(registry(), {"sec": datetime(2026, 12, 4)}, NOW)


def test_scheduler_runs_source_when_cadence_elapsed():
    result = run_due_sources(registry(), {"sec": NOW - timedelta(hours=25)}, NOW)
    assert len(result.batches) == 1
    assert result.coverage[0].state == "SUCCESS"


def test_scheduler_skips_source_before_cadence_elapsed():
    result = run_due_sources(registry(), {"sec": NOW - timedelta(hours=23)}, NOW)
    assert result.batches == ()
    assert result.coverage[0].state == "NOT_RUN"



def test_scheduler_rejects_future_previous_attempt():
    with pytest.raises(ValueError, match="cannot be in the future"):
        run_due_sources(
            registry(), {"sec": NOW + timedelta(minutes=1)}, NOW
        )



class AttemptStore:
    def __init__(self, rows):
        self.rows = rows

    def latest_source_attempts(self):
        return self.rows


@pytest.mark.parametrize("rows", [
    None,
    ["not-a-dictionary"],
    {"SEC EDGAR": None},
    {"SEC EDGAR": {}},
    {"SEC EDGAR": {"retrieved_at": "bad-date"}},
    {"SEC EDGAR": {"retrieved_at": "2026-12-05T12:00:00"}},
])
def test_load_last_attempts_rejects_malformed_persisted_rows(rows):
    from v36.source_scheduler import load_last_attempts
    with pytest.raises((TypeError, ValueError)):
        load_last_attempts(registry(), AttemptStore(rows))


def test_load_last_attempts_maps_persisted_source_name_to_stable_id():
    from v36.source_scheduler import load_last_attempts
    rows = {
        "SEC EDGAR": {
            "market": "US",
            "retrieved_at": "2026-12-05T11:00:00+00:00",
            "state": "SUCCESS",
        }
    }
    assert load_last_attempts(registry(), AttemptStore(rows)) == {
        "sec": datetime(2026, 12, 5, 11, tzinfo=timezone.utc)
    }


def test_load_last_attempts_requires_store_loader():
    from v36.source_scheduler import load_last_attempts
    with pytest.raises(TypeError, match="latest_source_attempts"):
        load_last_attempts(registry(), object())



@pytest.mark.parametrize("attempts", [{None: NOW}, {1: NOW}, {" ": NOW}])
def test_scheduler_rejects_non_string_source_id_keys(attempts):
    with pytest.raises(ValueError, match="source ID strings"):
        run_due_sources(registry(), attempts, NOW)


def test_load_last_attempts_rejects_persisted_market_mismatch():
    from v36.source_scheduler import load_last_attempts
    rows = {
        "SEC EDGAR": {
            "market": "JP",
            "retrieved_at": "2026-12-05T11:00:00+00:00",
            "state": "SUCCESS",
        }
    }
    with pytest.raises(ValueError, match="market mismatch"):
        load_last_attempts(registry(), AttemptStore(rows))
