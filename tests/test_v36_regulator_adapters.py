from datetime import date,datetime,timezone
from v36.adapters import AdapterBatch
from v36.regulator_adapters import EdinetDailyAdapter,DartDirectoryAdapter

class Edinet:
    def fetch_batch(self,day):
        assert day==date(2026,12,5)
        return AdapterBatch("Japan FSA EDINET filings","JP",
            datetime(2026,12,5,tzinfo=timezone.utc),"https://api.edinet-fsa.go.jp",())

class Dart:
    def fetch_batch(self):
        return AdapterBatch("South Korea DART Open API","KR",
            datetime(2026,12,5,tzinfo=timezone.utc),"https://opendart.fss.or.kr",())

def test_edinet_wrapper_matches_common_adapter_contract():
    adapter=EdinetDailyAdapter(Edinet(),date(2026,12,5))
    assert adapter.fetch_issuers().market=="JP"

def test_dart_wrapper_matches_common_adapter_contract():
    adapter=DartDirectoryAdapter(Dart())
    assert adapter.fetch_issuers().market=="KR"


def test_runtime_keys_create_only_matching_regulator_factories():
    from v36.regulator_adapters import configured_regulator_factories
    assert configured_regulator_factories()=={}
    factories=configured_regulator_factories(edinet_api_key="edinet-secret")
    assert set(factories)=={"edinet-jp"}
    assert factories["edinet-jp"]().market=="JP"
    factories=configured_regulator_factories(dart_api_key="dart-secret")
    assert set(factories)=={"dart-kr"}
    assert factories["dart-kr"]().market=="KR"


def test_edinet_runtime_registry_reaches_common_runner_and_coverage(monkeypatch):
    from v36 import regulator_adapters
    from v36.global_sources import build_runtime_global_registry
    from v36.source_runner import run_source_registry

    class RuntimeEdinetClient:
        def __init__(self, api_key):
            assert api_key == "fixture-edinet-key"

        def fetch_batch(self, day):
            assert day == date(2026, 12, 5)
            return AdapterBatch(
                "Japan FSA EDINET filings", "JP",
                datetime(2026, 12, 5, tzinfo=timezone.utc),
                "https://api.edinet-fsa.go.jp", (),
            )

    monkeypatch.setattr(regulator_adapters, "EdinetClient", RuntimeEdinetClient)
    registry = build_runtime_global_registry(
        edinet_api_key="fixture-edinet-key",
        edinet_filing_date=date(2026, 12, 5),
    )
    result = run_source_registry(registry, datetime(2026, 12, 5, tzinfo=timezone.utc))

    edinet_coverage = next(row for row in result.coverage if row.market == "JP")
    assert edinet_coverage.source_name == "Japan FSA EDINET filings"
    assert edinet_coverage.state == "SUCCESS"
    assert edinet_coverage.discovered_records == 0
    assert result.errors == ()
    assert len(result.batches) == 1
    assert result.batches[0].source_name == "Japan FSA EDINET filings"
