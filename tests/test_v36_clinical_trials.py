from datetime import datetime, timezone
import pytest
from v36.issuers import Issuer
from v36.clinical_trials import normalize_clinical_study, match_trial_sponsor

def study(sponsor="Example Therapeutics Inc"):
    return {"protocolSection":{
        "identificationModule":{"nctId":"NCT01234567","briefTitle":"Example Phase 2 Study",
            "organization":{"fullName":sponsor}},
        "designModule":{"phases":["PHASE2"]},
        "statusModule":{"overallStatus":"RECRUITING","startDateStruct":{"date":"2026-01-01"},
            "primaryCompletionDateStruct":{"date":"2027-01-01"},
            "studyLastUpdateSubmitDate":"2026-11-20","studyFirstSubmitDateStruct":{"date":"2025-08-01"}},
        "conditionsModule":{"conditions":["Cancer"]},
        "armsInterventionsModule":{"interventions":[{"name":"Example Drug"}]}}}

def test_normalizes_clinical_study_with_source_and_dates():
    result=normalize_clinical_study(study(),datetime(2026,12,5,tzinfo=timezone.utc))
    assert result.nct_id=="NCT01234567"
    assert result.phase==("PHASE2",)
    assert result.interventions==("Example Drug",)
    assert result.source_url.endswith("/NCT01234567")
    assert result.last_update_submitted=="2026-11-20"
    assert result.study_first_submitted=="2025-08-01"

def test_exact_name_match_is_still_only_a_review_lead():
    issuer=Issuer("issuer-1","Example Therapeutics Inc","US")
    result=match_trial_sponsor(issuer,normalize_clinical_study(study()))
    assert result.status=="EXACT_NAME_REVIEW"
    assert "still require verification" in result.warning

def test_fuzzy_or_overlapping_sponsor_is_not_verified():
    issuer=Issuer("issuer-1","Example Therapeutics Inc","US")
    result=match_trial_sponsor(issuer,normalize_clinical_study(study("Example Therapeutics")))
    assert result.status=="STRONG_OVERLAP_REVIEW"

def test_missing_sponsor_is_unknown():
    issuer=Issuer("issuer-1","Example Therapeutics Inc","US")
    result=match_trial_sponsor(issuer,normalize_clinical_study(study(None)))
    assert result.status=="UNKNOWN"

def test_invalid_nct_id_is_rejected():
    data=study()
    data["protocolSection"]["identificationModule"]["nctId"]="bad"
    with pytest.raises(ValueError):
        normalize_clinical_study(data)


def test_invalid_conditions_shape_is_rejected():
    data=study()
    data["protocolSection"]["conditionsModule"]["conditions"]="not-a-list"
    with pytest.raises(ValueError):
        normalize_clinical_study(data)


def _study_payload(nct):
    data=study()
    data["protocolSection"]["identificationModule"]["nctId"]=nct
    return data

def test_clinical_trials_client_follows_bounded_pagination():
    import json
    from v36.clinical_trials import ClinicalTrialsClient
    responses=[
        {"studies":[_study_payload("NCT00000001")],"nextPageToken":"next"},
        {"studies":[_study_payload("NCT00000002")]}
    ]
    seen=[]
    class Response:
        def __init__(self,payload): self.payload=payload
        def read(self,size=-1): return json.dumps(self.payload).encode()
        def close(self): pass
    def opener(request,timeout):
        seen.append(request.full_url)
        return Response(responses.pop(0))
    leads=ClinicalTrialsClient(opener=opener).search_sponsor("Example Bio",page_size=10)
    assert [lead.nct_id for lead in leads]==["NCT00000001","NCT00000002"]
    assert "pageToken=next" in seen[1]

def test_clinical_trials_client_caps_pagination_pages():
    import json
    from v36.clinical_trials import ClinicalTrialsClient
    calls=[]
    class Response:
        def read(self,size=-1): return json.dumps({"studies":[],"nextPageToken":"next"}).encode()
        def close(self): pass
    client=ClinicalTrialsClient(opener=lambda *a,**k:(calls.append(1) or Response()))
    with pytest.raises(RuntimeError,match="page limit reached"):
        client.search_sponsor("Example",max_pages=2)
    assert len(calls)==2

def test_clinical_trials_client_rejects_repeated_page_token():
    import json
    from v36.clinical_trials import ClinicalTrialsClient
    class Response:
        def read(self,size=-1): return json.dumps({"studies":[],"nextPageToken":"same"}).encode()
        def close(self): pass
    client=ClinicalTrialsClient(opener=lambda *a,**k:Response())
    with pytest.raises(ValueError):
        client.search_sponsor("Example",max_pages=3)

def test_clinical_trials_client_rejects_oversized_response():
    from v36.clinical_trials import ClinicalTrialsClient
    class Response:
        def read(self,size=-1): return b"x"*100
        def close(self): pass
    client=ClinicalTrialsClient(opener=lambda *a,**k:Response(),max_response_bytes=10)
    with pytest.raises(ValueError):
        client.search_sponsor("Example")

def test_clinical_trials_client_validates_query_and_pagination():
    from v36.clinical_trials import ClinicalTrialsClient
    client=ClinicalTrialsClient(opener=lambda *a,**k:None)
    with pytest.raises(ValueError): client.search_sponsor("")
    with pytest.raises(ValueError): client.search_sponsor("Example",page_size=1001)


def test_alias_sponsor_match_is_still_only_a_review_lead():
    from v36.clinical_trials import match_trial_to_issuer_names
    issuer=Issuer("issuer-1","Parent Holdings Inc","US",aliases=("Example Therapeutics Inc",))
    result=match_trial_to_issuer_names(issuer,normalize_clinical_study(study()))
    assert result.status=="EXACT_NAME_REVIEW"

def test_multiple_issuer_alias_matches_are_reviewed_without_auto_confirmation():
    from v36.clinical_trials import match_trials_to_issuers
    issuer=Issuer("issuer-1","Example Therapeutics Inc","US",aliases=("Example Therapeutics",))
    result=match_trials_to_issuers((normalize_clinical_study(study()),),(issuer,))
    assert len(result)==1
    assert result[0].status in {"EXACT_NAME_REVIEW","AMBIGUOUS_ALIAS_REVIEW"}

def test_identical_nct_records_are_deduplicated_and_conflicts_quarantined():
    from v36.clinical_trials import deduplicate_clinical_studies
    item=normalize_clinical_study(study())
    same=normalize_clinical_study(study(),item.retrieved_at)
    conflict=normalize_clinical_study(study("Different Sponsor"),item.retrieved_at)
    unique,warnings,conflicted=deduplicate_clinical_studies((item,same))
    assert unique==(item,) and not warnings and not conflicted
    unique,warnings,conflicted=deduplicate_clinical_studies((item,conflict,item))
    assert unique==() and "NCT01234567" in conflicted and warnings

def test_search_issuer_queries_legal_name_and_aliases_and_deduplicates():
    import json
    from v36.clinical_trials import ClinicalTrialsClient
    calls=[]
    class Response:
        def read(self,size=-1): return json.dumps({"studies":[_study_payload("NCT00000001")]}).encode()
        def close(self): pass
    def opener(request,timeout):
        calls.append(request.full_url)
        return Response()
    issuer=Issuer("issuer-1","Example Therapeutics Inc","US",aliases=("Example Bio KK",))
    studies,warnings,conflicts=ClinicalTrialsClient(opener=opener).search_issuer(issuer,page_size=10)
    assert len(calls)==2
    assert len(studies)==1
    assert not warnings and not conflicts

def test_match_trials_to_issuers_does_not_emit_no_match_noise():
    from v36.clinical_trials import match_trials_to_issuers
    issuer=Issuer("issuer-1","Unrelated Corporation","US")
    result=match_trials_to_issuers((normalize_clinical_study(study()),),(issuer,))
    assert result==()


def test_search_issuer_caps_alias_query_fanout_before_network_access():
    from v36.clinical_trials import ClinicalTrialsClient
    issuer=Issuer("issuer-1","Primary Bio","US",aliases=tuple(f"Alias Bio {i}" for i in range(3)))
    client=ClinicalTrialsClient(opener=lambda *a,**k:None)
    with pytest.raises(ValueError):
        client.search_issuer(issuer,max_queries=2)



@pytest.mark.parametrize("payload", [
    {"totalCount": 0},
    {"studies": [], "nextPageToken": 123},
    {"studies": [], "totalCount": -1},
])
def test_clinical_trials_client_rejects_malformed_api_response_metadata(payload):
    import json
    from v36.clinical_trials import ClinicalTrialsClient

    class Response:
        def read(self, size=-1): return json.dumps(payload).encode()
        def close(self): pass

    client = ClinicalTrialsClient(opener=lambda *a, **k: Response())
    with pytest.raises(ValueError):
        client.search_sponsor("Example")



@pytest.mark.parametrize("kwargs", [
    {"timeout":True},
    {"max_response_bytes":True},
    {"opener":"not-callable"},
])
def test_clinical_trials_client_rejects_invalid_runtime_configuration(kwargs):
    from v36.clinical_trials import ClinicalTrialsClient
    with pytest.raises((TypeError,ValueError)):
        ClinicalTrialsClient(**kwargs)


@pytest.mark.parametrize("mutate", [
    lambda data: data["protocolSection"]["identificationModule"]["organization"].update({"fullName": 42}),
    lambda data: data["protocolSection"]["statusModule"].update({"overallStatus": []}),
    lambda data: data["protocolSection"]["statusModule"].update({"startDateStruct": "2026-01-01"}),
    lambda data: data["protocolSection"]["statusModule"]["startDateStruct"].update({"date": 20260101}),
])
def test_normalizer_rejects_malformed_sponsor_and_status_metadata(mutate):
    data = study()
    mutate(data)
    with pytest.raises(ValueError):
        normalize_clinical_study(data)


def test_clinical_trials_retries_429_and_respects_bounded_retry_after():
    import io, json
    from urllib.error import HTTPError
    from v36.clinical_trials import ClinicalTrialsClient
    calls, waits = [], []
    class Response:
        def read(self, size=-1): return json.dumps({"studies": []}).encode()
        def close(self): pass
    def opener(request, timeout):
        calls.append(request.full_url)
        if len(calls) == 1:
            raise HTTPError(request.full_url, 429, "rate limited", {"Retry-After": "99"}, io.BytesIO())
        return Response()
    client = ClinicalTrialsClient(opener=opener, sleeper=waits.append,
                                  random_fn=lambda: 0, max_retry_delay=2)
    assert client.search_sponsor("Example") == ()
    assert len(calls) == 2 and waits == [2.0]


def test_clinical_trials_retries_transient_503_then_succeeds():
    import io, json
    from urllib.error import HTTPError
    from v36.clinical_trials import ClinicalTrialsClient
    calls, waits = [], []
    class Response:
        def read(self, size=-1): return json.dumps({"studies": []}).encode()
        def close(self): pass
    def opener(request, timeout):
        calls.append(1)
        if len(calls) < 3:
            raise HTTPError(request.full_url, 503, "unavailable", {}, io.BytesIO())
        return Response()
    client = ClinicalTrialsClient(opener=opener, sleeper=waits.append, random_fn=lambda: 0)
    assert client.search_sponsor("Example") == ()
    assert len(calls) == 3 and waits == [0.25, 0.5]


def test_clinical_trials_retries_network_error_and_stops_at_budget():
    from urllib.error import URLError
    from v36.clinical_trials import ClinicalTrialsClient
    calls, waits = [], []
    def opener(request, timeout):
        calls.append(1)
        raise URLError("temporary network failure")
    client = ClinicalTrialsClient(opener=opener, sleeper=waits.append,
                                  random_fn=lambda: 0, max_retries=2)
    with pytest.raises(URLError):
        client.search_sponsor("Example")
    assert len(calls) == 3 and len(waits) == 2


def test_clinical_trials_does_not_retry_permanent_http_error():
    import io
    from urllib.error import HTTPError
    from v36.clinical_trials import ClinicalTrialsClient
    calls, waits = [], []
    def opener(request, timeout):
        calls.append(1)
        raise HTTPError(request.full_url, 403, "forbidden", {}, io.BytesIO())
    client = ClinicalTrialsClient(opener=opener, sleeper=waits.append)
    with pytest.raises(HTTPError):
        client.search_sponsor("Example")
    assert len(calls) == 1 and waits == []


def test_clinical_trials_validates_retry_configuration():
    from v36.clinical_trials import ClinicalTrialsClient
    with pytest.raises(ValueError):
        ClinicalTrialsClient(max_retries=6)
    with pytest.raises(ValueError):
        ClinicalTrialsClient(base_delay=2, max_retry_delay=1)
