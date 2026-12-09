from datetime import datetime, timezone

import pytest

from v36.clinical_trials import ClinicalStudyLead, SponsorMatch


def study(**overrides):
    values = dict(
        nct_id="NCT00000001",
        title="Example phase 2 study",
        sponsor_name="Example Bio",
        phase=("PHASE2",),
        overall_status="RECRUITING",
        start_date=None,
        primary_completion_date=None,
        conditions=("Condition",),
        interventions=("Drug",),
        source_url="https://clinicaltrials.gov/study/NCT00000001",
        retrieved_at=datetime(2026, 12, 5, tzinfo=timezone.utc),
    )
    values.update(overrides)
    return ClinicalStudyLead(**values)


def test_clinical_study_requires_timezone_aware_retrieval_time():
    with pytest.raises(ValueError, match="timezone-aware"):
        study(retrieved_at=datetime(2026, 12, 5))


@pytest.mark.parametrize("overrides", [
    {"nct_id": "bad-id"},
    {"title": ""},
    {"source_url": "https://clinicaltrials.gov/study/NCT00000002"},
    {"phase": ["PHASE2"]},
])
def test_clinical_study_rejects_malformed_core_fields(overrides):
    with pytest.raises(ValueError):
        study(**overrides)


def test_sponsor_match_requires_valid_status_similarity_and_warning():
    with pytest.raises(ValueError, match="status"):
        SponsorMatch("issuer-1", "NCT00000001", "CONFIRMED", 1.0, "Review")
    with pytest.raises(ValueError, match="similarity"):
        SponsorMatch("issuer-1", "NCT00000001", "EXACT_NAME_REVIEW", 1.1, "Review")
    with pytest.raises(ValueError, match="warning"):
        SponsorMatch("issuer-1", "NCT00000001", "EXACT_NAME_REVIEW", 1.0, "")



def test_equal_best_legal_name_and_alias_matches_are_explicitly_ambiguous():
    from v36.issuers import Issuer
    from v36.clinical_trials import match_trial_to_issuer_names

    issuer = Issuer(
        "issuer-1", "Example Bio", "US",
        aliases=("Example-Bio",),
    )
    lead = study()
    result = match_trial_to_issuer_names(issuer, lead)
    assert result.status == "AMBIGUOUS_ALIAS_REVIEW"
    assert result.issuer_id == issuer.issuer_id
    assert result.nct_id == lead.nct_id



def test_clinical_trials_client_rejects_non_issuer_search_input():
    from v36.clinical_trials import ClinicalTrialsClient
    with pytest.raises(TypeError, match="canonical Issuer"):
        ClinicalTrialsClient().search_issuer(object())



@pytest.mark.parametrize("field", [
    "sponsor_name", "overall_status", "start_date",
    "primary_completion_date", "last_update_submitted",
    "study_first_submitted",
])
def test_clinical_study_optional_metadata_must_be_string_or_none(field):
    with pytest.raises(ValueError, match=field):
        study(**{field: 42})
