from datetime import datetime, timezone

import pytest

from v36.biotech_candidates import BiotechCandidateAssessment
from v36.clinical_trials import ClinicalStudyLead, SponsorMatch
from v36.issuer_profile import ClinicalTrialLink, IssuerProfile, build_issuer_profile


def assessment(issuer_id="issuer-1"):
    return BiotechCandidateAssessment(
        issuer_id, "REVIEW", ("PIPELINE_DISCLOSURE",), 0, 1,
        ("https://issuer.example/pipeline",), "Review only",
    )


def study(nct_id="NCT00000001"):
    return ClinicalStudyLead(
        nct_id, "Example phase 2 study", "Example Bio", ("PHASE2",),
        "RECRUITING", None, None, ("Condition",), ("Drug",),
        f"https://clinicaltrials.gov/study/{nct_id}",
        datetime(2026, 12, 5, tzinfo=timezone.utc),
    )


def sponsor(nct_id="NCT00000001", issuer_id="issuer-1"):
    return SponsorMatch(
        issuer_id, nct_id, "EXACT_NAME_REVIEW", 1.0,
        "Sponsor identity requires manual review",
    )


def test_clinical_trial_link_requires_matching_typed_study_and_sponsor():
    with pytest.raises(ValueError, match="NCT IDs must agree"):
        ClinicalTrialLink(study(), sponsor("NCT00000002"))
    with pytest.raises(TypeError, match="ClinicalStudyLead"):
        ClinicalTrialLink(object(), sponsor())


def test_issuer_profile_builder_produces_validated_profile():
    profile = build_issuer_profile(
        "issuer-1", "2026-12-05", assessment(),
        (study(),), (sponsor(),),
    )
    assert profile.issuer_id == "issuer-1"
    assert len(profile.clinical_trial_links) == 1


def test_issuer_profile_rejects_mismatched_biotech_assessment():
    valid = build_issuer_profile("issuer-1", "2026-12-05", assessment())
    with pytest.raises(ValueError, match="assessment issuer mismatch"):
        IssuerProfile(
            **{
                **valid.__dict__,
                "biotech_assessment": assessment("issuer-2"),
            }
        )


def test_issuer_profile_rejects_mutable_or_untyped_evidence_collections():
    valid = build_issuer_profile("issuer-1", "2026-12-05", assessment())
    with pytest.raises(TypeError, match="clinical_trial_links"):
        IssuerProfile(**{**valid.__dict__, "clinical_trial_links": []})
    with pytest.raises(TypeError, match="warnings"):
        IssuerProfile(**{**valid.__dict__, "warnings": ["mutable"]})


def test_issuer_profile_rejects_duplicate_clinical_trial_links():
    valid = build_issuer_profile("issuer-1", "2026-12-05", assessment())
    link = ClinicalTrialLink(study(), sponsor())
    with pytest.raises(ValueError, match="unique NCT IDs"):
        IssuerProfile(
            **{**valid.__dict__, "clinical_trial_links": (link, link)}
        )



def test_issuer_profile_rejects_clinical_links_for_another_issuer():
    valid = build_issuer_profile("issuer-1", "2026-12-05", assessment())
    other_issuer_link = ClinicalTrialLink(
        study(), sponsor(issuer_id="issuer-2")
    )
    with pytest.raises(ValueError, match="another issuer"):
        IssuerProfile(
            **{**valid.__dict__, "clinical_trial_links": (other_issuer_link,)}
        )
