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
