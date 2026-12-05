from datetime import datetime, timezone

import pytest

from v36.clinical_trials import normalize_clinical_study


NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)


def payload():
    return {
        "protocolSection": {
            "identificationModule": {
                "nctId": "NCT00000001",
                "briefTitle": "Example phase 2 study",
                "organization": {"fullName": "Example Bio"},
            },
            "designModule": {"phases": ["PHASE2"]},
            "statusModule": {"overallStatus": "RECRUITING"},
            "conditionsModule": {"conditions": ["Condition"]},
            "armsInterventionsModule": {"interventions": [{"name": "Drug"}]},
        }
    }


def test_normalizer_accepts_valid_nested_study_payload():
    result = normalize_clinical_study(payload(), NOW)
    assert result.nct_id == "NCT00000001"
    assert result.phase == ("PHASE2",)
    assert result.conditions == ("Condition",)
    assert result.interventions == ("Drug",)


@pytest.mark.parametrize("section", [
    "identificationModule", "designModule", "statusModule",
    "conditionsModule", "armsInterventionsModule",
])
def test_normalizer_rejects_non_object_nested_modules(section):
    item = payload()
    item["protocolSection"][section] = []
    with pytest.raises(ValueError, match="object"):
        normalize_clinical_study(item, NOW)


@pytest.mark.parametrize("field,value", [
    ("conditions", [None]),
    ("interventions", ["Drug"]),
    ("phases", [None]),
])
def test_normalizer_rejects_malformed_nested_collections(field, value):
    item = payload()
    if field == "conditions":
        item["protocolSection"]["conditionsModule"]["conditions"] = value
    elif field == "interventions":
        item["protocolSection"]["armsInterventionsModule"]["interventions"] = value
    else:
        item["protocolSection"]["designModule"]["phases"] = value
    with pytest.raises(ValueError):
        normalize_clinical_study(item, NOW)


def test_normalizer_rejects_non_datetime_retrieval_time():
    with pytest.raises(ValueError, match="timezone-aware datetime"):
        normalize_clinical_study(payload(), "2026-12-05")



def test_normalizer_rejects_malformed_protocol_and_sponsor_objects():
    item=payload()
    item["protocolSection"]=[]
    with pytest.raises(ValueError,match="protocolSection"):
        normalize_clinical_study(item,NOW)
    item=payload()
    item["protocolSection"]["identificationModule"]["organization"]=[]
    with pytest.raises(ValueError,match="sponsor organization"):
        normalize_clinical_study(item,NOW)
