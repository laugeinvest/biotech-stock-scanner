import pytest
from v36.biotech_candidates import BiotechEvidence,assess_biotech_candidate

def ev(kind="INDUSTRY_CLASSIFICATION",verified=True,url="https://registry.example/company"):
    return BiotechEvidence("issuer-1",kind,url,"2026-12-01",verified,"Official source indicates relevant activity")

def test_two_independent_verified_categories_raise_review_priority_not_confirmation():
    result=assess_biotech_candidate("issuer-1",(ev(),ev("PIPELINE_DISCLOSURE",url="https://issuer.example/pipeline")))
    assert result.triage_status=="HIGH_REVIEW_PRIORITY"
    assert "not a definitive" in result.warning

def test_one_verified_category_is_only_review():
    result=assess_biotech_candidate("issuer-1",(ev(),))
    assert result.triage_status=="REVIEW"

def test_unverified_leads_do_not_raise_verified_evidence_count():
    result=assess_biotech_candidate("issuer-1",(ev(verified=False),))
    assert result.triage_status=="UNVERIFIED_LEAD"
    assert result.verified_evidence_types==()

def test_other_issuer_evidence_is_not_counted():
    result=assess_biotech_candidate("issuer-2",(ev(),))
    assert result.triage_status=="UNKNOWN"

def test_non_https_evidence_is_rejected():
    with pytest.raises(ValueError):
        BiotechEvidence("issuer-1","PIPELINE_DISCLOSURE","http://example.org","2026-12-01",True,"Pipeline")


def test_two_evidence_types_from_one_document_do_not_count_as_independent_sources():
    result=assess_biotech_candidate("issuer-1",(ev(),ev("PIPELINE_DISCLOSURE")))
    assert result.triage_status=="REVIEW"
    assert result.independent_verified_sources==1

def test_verified_flag_must_be_boolean():
    with pytest.raises(ValueError):
        BiotechEvidence("issuer-1", "PIPELINE_DISCLOSURE",
            "https://issuer.example/pipeline", "2026-12-01", 1, "Pipeline")


def test_observed_date_must_be_text():
    with pytest.raises(ValueError):
        BiotechEvidence("issuer-1", "PIPELINE_DISCLOSURE",
            "https://issuer.example/pipeline", 20261201, True, "Pipeline")


def test_evidence_identity_and_detail_must_be_nonempty_strings():
    with pytest.raises(ValueError):
        BiotechEvidence("", "PIPELINE_DISCLOSURE",
            "https://issuer.example/pipeline", "2026-12-01", True, "Pipeline")
    with pytest.raises(ValueError):
        BiotechEvidence("issuer-1", "PIPELINE_DISCLOSURE",
            "https://issuer.example/pipeline", "2026-12-01", True, "")
