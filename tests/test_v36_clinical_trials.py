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
            "primaryCompletionDateStruct":{"date":"2027-01-01"}},
        "conditionsModule":{"conditions":["Cancer"]},
        "armsInterventionsModule":{"interventions":[{"name":"Example Drug"}]}}}

def test_normalizes_clinical_study_with_source_and_dates():
    result=normalize_clinical_study(study(),datetime(2026,12,5,tzinfo=timezone.utc))
    assert result.nct_id=="NCT01234567"
    assert result.phase==("PHASE2",)
    assert result.interventions==("Example Drug",)
    assert result.source_url.endswith("/NCT01234567")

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
    leads=ClinicalTrialsClient(opener=lambda *a,**k:(calls.append(1) or Response())).search_sponsor("Example",max_pages=2)
    assert leads==()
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
