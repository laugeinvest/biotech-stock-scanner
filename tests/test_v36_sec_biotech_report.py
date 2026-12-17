from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from v36.clinical_enrichment import ClinicalIssuerCoverage, ClinicalTrialsEnrichment
from v36.clinical_trials import ClinicalStudyLead, SponsorMatch
from v36.sec_biotech_report import build_sec_biotech_report


def pipeline(rows=(), warnings=(), source_status=None):
    return SimpleNamespace(
        as_of="2026-12-17",
        issuers=tuple(rows),
        warnings=tuple(warnings),
        source_status=source_status or {"SEC_SUBMISSIONS_DISCOVERY": "SUCCESS", "SEC_COMPANYFACTS": "SUCCESS"},
    )


def issuer_row():
    return SimpleNamespace(
        issuer_id="sec-cik-0000000001",
        triage_status="REVIEW",
        evidence_urls=("https://www.sec.gov/Archives/edgar/data/1/filing.htm",),
        companyfacts_url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json",
        companyfacts_count=12,
        cash_runway=None,
        recent_filings=({"form": "10-Q", "filing_date": "2026-11-01", "url": "https://www.sec.gov/Archives/edgar/data/1/q.htm"},),
        warnings=(),
    )


def test_empty_pipeline_is_explicitly_not_a_biotech_analysis():
    report = build_sec_biotech_report(pipeline(), "2026-12-17")
    assert report["status"] == "NO_CANDIDATES"
    assert report["candidate_count"] == 0
    assert report["source_status"]["CLINICALTRIALS_GOV"] == "NOT_ATTEMPTED"
    assert report["source_status"]["SEC"] == "SUCCESS"



def test_sec_aggregate_status_is_failed_when_companyfacts_failed():
    report = build_sec_biotech_report(
        pipeline(
            (issuer_row(),),
            source_status={
                "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
                "SEC_COMPANYFACTS": "FAILED",
            },
        ),
        "2026-12-17",
    )
    assert report["source_status"]["SEC"] == "FAILED"
    assert report["status"] == "PARTIAL_ANALYSIS"


def test_report_joins_trial_review_lead_without_confirming_sponsorship():
    study = ClinicalStudyLead(
        nct_id="NCT01234567",
        title="Example phase 1 study",
        sponsor_name="Example Therapeutics",
        phase=("PHASE1",),
        overall_status="RECRUITING",
        start_date="2026-01",
        primary_completion_date="2027-01",
        conditions=("Rare disease",),
        interventions=("Study drug",),
        source_url="https://clinicaltrials.gov/study/NCT01234567",
        retrieved_at=datetime(2026, 12, 17, tzinfo=timezone.utc),
    )
    match = SponsorMatch(
        issuer_id="sec-cik-0000000001",
        nct_id="NCT01234567",
        status="EXACT_NAME_REVIEW",
        similarity=1.0,
        warning="Exact name only; verify legal entity",
    )
    clinical = ClinicalTrialsEnrichment(
        studies=(study,),
        sponsor_matches=(match,),
        coverage=(ClinicalIssuerCoverage("sec-cik-0000000001", "SUCCESS", 1, 1),),
        conflicted_study_ids=(),
        errors=(),
    )
    report = build_sec_biotech_report(
        pipeline((issuer_row(),)), "2026-12-17", clinical
    )
    candidate = report["candidates"][0]
    trial = candidate["clinical_trials"][0]
    assert report["status"] == "PARTIAL_ANALYSIS"
    assert trial["nct_id"] == "NCT01234567"
    assert trial["sponsor_attribution"] == "REVIEW_ONLY_NOT_CONFIRMED"
    assert candidate["opportunity_score"] is None
    assert candidate["risk_score"] is None
    assert candidate["evidence_confidence"] is None
    assert candidate["data_coverage"] is None
    assert candidate["score_status"] == "NOT_AVAILABLE_NO_VALIDATED_SIGNAL_CARD"
    assert "https://clinicaltrials.gov/study/NCT01234567" in candidate["source_urls"]


def test_partial_clinical_coverage_propagates_to_report_status():
    clinical = ClinicalTrialsEnrichment(
        studies=(), sponsor_matches=(),
        coverage=(ClinicalIssuerCoverage("sec-cik-0000000001", "FAILED", 0, 0),),
        conflicted_study_ids=(), errors=("ClinicalTrials.gov timeout",),
    )
    report = build_sec_biotech_report(
        pipeline((issuer_row(),)), "2026-12-17", clinical
    )
    assert report["source_status"]["CLINICALTRIALS_GOV"] == "PARTIAL"
    assert report["source_status"]["SEC"] == "SUCCESS"
    assert report["status"] == "PARTIAL_ANALYSIS"
    assert "ClinicalTrials.gov timeout" in report["warnings"]


def test_report_rejects_mismatched_pipeline_date():
    with pytest.raises(ValueError, match="pipeline result date"):
        build_sec_biotech_report(pipeline(), "2026-12-18")

def test_missing_clinical_issuer_coverage_is_partial_not_success():
    clinical = ClinicalTrialsEnrichment(
        studies=(), sponsor_matches=(), coverage=(),
        conflicted_study_ids=(), errors=(),
    )
    report = build_sec_biotech_report(
        pipeline((issuer_row(),)), "2026-12-17", clinical
    )
    assert report["source_status"]["CLINICALTRIALS_GOV"] == "PARTIAL"
    assert report["status"] == "PARTIAL_ANALYSIS"
