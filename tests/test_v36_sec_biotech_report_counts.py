from types import SimpleNamespace

from v36.sec_biotech_report import build_sec_biotech_report


def _row(issuer_id, evidence_types):
    return SimpleNamespace(
        issuer_id=issuer_id,
        triage_status="REVIEW",
        evidence_urls=("https://data.sec.gov/submissions/CIK0000000001.json",),
        companyfacts_url=None,
        companyfacts_count=None,
        cash_runway=None,
        recent_filings=(),
        warnings=(),
        verified_evidence_types=tuple(evidence_types),
        independent_verified_sources=1 if evidence_types else 0,
        evidence_details=(),
        financing_review_leads=(),
    )


def test_report_separates_sic_only_review_queue_from_biotech_specific_evidence():
    pipeline = SimpleNamespace(
        as_of="2026-12-26",
        issuers=(
            _row("sec-cik-0000000001", ("INDUSTRY_CLASSIFICATION",)),
            _row("sec-cik-0000000002", ("INDUSTRY_CLASSIFICATION", "PIPELINE_DISCLOSURE")),
        ),
        warnings=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
        status="SUCCESS",
        universe_count=2,
    )

    report = build_sec_biotech_report(pipeline, "2026-12-26")

    assert report["candidate_count"] == 2
    assert report["review_lead_count"] == 2
    assert report["biotech_specific_evidence_lead_count"] == 1
    assert report["industry_only_review_lead_count"] == 1
