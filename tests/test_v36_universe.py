from datetime import datetime, timezone
from v36.adapters import AdapterBatch
from v36.issuers import Issuer,Listing
from v36.universe import build_global_universe

def batch(source,issuer):
    return AdapterBatch(source,"US",datetime(2026,12,5,tzinfo=timezone.utc),
        "https://example.org/"+source,(issuer,))

def test_exact_identical_issuer_records_deduplicate_across_sources():
    issuer=Issuer("sec-cik-0000000123","Example Bio","US")
    result=build_global_universe((batch("SEC",issuer),batch("filing-source",issuer)))
    assert len(result.issuers)==1
    assert result.quarantined_issuer_ids==()

def test_conflicting_records_with_same_stable_id_are_quarantined():
    a=Issuer("sec-cik-0000000123","Example Bio","US")
    b=Issuer("sec-cik-0000000123","Example Therapeutics","US")
    result=build_global_universe((batch("SEC",a),batch("filing-source",b)))
    assert result.issuers==()
    assert result.quarantined_issuer_ids==("sec-cik-0000000123",)

def test_different_ids_with_same_name_are_not_fuzzy_merged():
    a=Issuer("edinet:E12345","Example Bio","JP")
    b=Issuer("dart:00123456","Example Bio","KR")
    result=build_global_universe((batch("EDINET",a),batch("DART",b)))
    assert len(result.issuers)==2

def test_source_warnings_are_reflected_as_partial_coverage():
    issuer=Issuer("issuer-1","Example Bio","US")
    source=AdapterBatch("SEC","US",datetime(2026,12,5,tzinfo=timezone.utc),
        "https://example.org/sec",(issuer,),("Universe may be incomplete",))
    result=build_global_universe((source,))
    assert result.source_coverage[0].state=="PARTIAL"
    assert result.source_coverage[0].coverage_ratio is None
