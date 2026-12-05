from datetime import date,datetime,timezone
from v36.adapters import AdapterBatch
from v36.regulator_adapters import EdinetDailyAdapter,DartDirectoryAdapter

class Edinet:
    def fetch_batch(self,day):
        assert day==date(2026,12,5)
        return AdapterBatch("Japan FSA EDINET API v2","JP",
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
