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

    assert report["candidate_count"] == 1
    assert len(report["candidates"]) == 1
    assert report["review_lead_count"] == 2
    assert report["biotech_specific_evidence_lead_count"] == 1
    assert report["industry_only_review_lead_count"] == 1
    assert report["analysis_counts"]["without_validated_signal_card"] == 1
    assert report["analysis_counts"]["opportunity_score_available"] == 0
    assert report["analysis_counts"]["risk_score_available"] == 0
    assert report["analysis_counts"]["clinical_trial_review_lead_count"] == 0



def test_unscored_sec_lead_keeps_opportunity_risk_and_confidence_unknown():
    pipeline = SimpleNamespace(
        as_of="2026-12-26",
        issuers=(_row("sec-cik-0000000001", ("INDUSTRY_CLASSIFICATION", "PIPELINE_DISCLOSURE")),),
        warnings=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
        status="SUCCESS",
        universe_count=1,
    )

    report = build_sec_biotech_report(pipeline, "2026-12-26")
    candidate = report["candidates"][0]

    assert report["status"] == "PARTIAL_ANALYSIS"
    assert candidate["opportunity_score"] is None
    assert candidate["risk_score"] is None
    assert candidate["evidence_confidence"] is None
    assert candidate["score_status"] == "NOT_AVAILABLE_NO_VALIDATED_SIGNAL_CARD"
    # The SEC filing-backed pipeline disclosure is one available source domain;
    # it does not validate a score or substitute for evidence confidence.
    assert candidate["data_coverage"] == 1 / 7
    assert candidate["source_coverage"]["available_domains"] == 1
    assert candidate["source_coverage"]["components"]["biotech_evidence"] is True
    assert report["analysis_counts"] == {
        "opportunity_score_available": 0,
        "risk_score_available": 0,
        "evidence_confidence_available": 0,
        "validated_intelligence_cards": 0,
        "incomplete_signal_cards": 0,
        "without_validated_signal_card": 1,
        "score_status_counts": {"NOT_AVAILABLE_NO_VALIDATED_SIGNAL_CARD": 1},
        "candidates_with_clinical_trial_review_leads": 0,
        "clinical_trial_review_lead_count": 0,
        "cash_runway_status_counts": {"NOT_AVAILABLE": 1},
        "dilution_status_counts": {"NOT_ASSESSED_NO_DOCUMENTED_INSTRUMENT_RECONCILIATION": 1},
    }



def test_single_partial_financial_signal_does_not_create_opportunity_or_risk_score():
    from v36.models import EvidenceLevel, EvidenceRef, Signal
    from v36.scoring import build_intelligence_card

    signal = Signal(
        name="financial_resilience",
        value=100.0,
        direction="POSITIVE",
        evidence_level=EvidenceLevel.PARTIAL,
        confidence=0.75,
        evidence=(EvidenceRef(
            source="SEC CompanyFacts",
            url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json",
            retrieved_at="2026-12-26T00:00:00+00:00",
            published_at="2026-12-20",
            document_id="0000000001-26-000001",
        ),),
        rationale="Four contiguous SEC-reported quarters; one partial financial dimension only.",
        as_of="2026-12-26",
    )

    card = build_intelligence_card(
        "sec-cik-0000000001", "NOT_AVAILABLE", "2026-12-26", [signal], []
    )

    assert card.opportunity_score is None
    assert card.risk_score is None
    assert card.evidence_confidence == 0.75
    assert card.data_coverage == 0.25
    assert "INSUFFICIENT_SIGNAL_COVERAGE" in card.warnings
    assert "RISK_DATA_INCOMPLETE" in card.warnings

    pipeline = SimpleNamespace(
        as_of="2026-12-26",
        issuers=(_row("sec-cik-0000000001", ("PIPELINE_DISCLOSURE",)),),
        warnings=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
        status="SUCCESS",
        universe_count=1,
    )
    report = build_sec_biotech_report(
        pipeline, "2026-12-26",
        intelligence_cards={"sec-cik-0000000001": card},
    )
    assert report["analysis_counts"]["incomplete_signal_cards"] == 1
    assert report["analysis_counts"]["evidence_confidence_available"] == 1
    assert report["analysis_counts"]["opportunity_score_available"] == 0
    assert report["analysis_counts"]["risk_score_available"] == 0

def test_empty_intelligence_card_is_not_mislabeled_as_validated_signal_card():
    from v36.models import IntelligenceCard
    from v36.sec_biotech_report import build_sec_biotech_report

    pipeline = SimpleNamespace(
        as_of="2026-12-26",
        issuers=(_row("sec-cik-0000000001", ("PIPELINE_DISCLOSURE",)),),
        warnings=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
        status="SUCCESS",
        universe_count=1,
    )
    empty_card = IntelligenceCard(
        issuer_id="sec-cik-0000000001",
        ticker="NOT_AVAILABLE",
        as_of="2026-12-26",
        opportunity_score=None,
        risk_score=None,
        evidence_confidence=None,
        data_coverage=0.0,
        signals=(),
    )

    report = build_sec_biotech_report(
        pipeline, "2026-12-26",
        intelligence_cards={"sec-cik-0000000001": empty_card},
    )
    candidate = report["candidates"][0]

    assert candidate["opportunity_score"] is None
    assert candidate["risk_score"] is None
    assert candidate["evidence_confidence"] is None
    assert candidate["score_status"] == "NOT_AVAILABLE_NO_VALIDATED_SIGNAL_CARD"



def test_markdown_exposes_analysis_counts_without_claiming_unavailable_scores():
    from v36.report import render_markdown

    pipeline = SimpleNamespace(
        as_of="2026-12-26",
        issuers=(
            _row("sec-cik-0000000001", ("PIPELINE_DISCLOSURE",)),
            _row("sec-cik-0000000002", ("INDUSTRY_CLASSIFICATION",)),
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
    markdown = render_markdown(report)
    assert report["candidate_count"] == 1
    assert len(report["candidates"]) == 1

    assert "**SEC review leads (not confirmed biotech companies):** 2" in markdown
    assert "**Leads with biotech-specific SEC evidence:** 1" in markdown
    assert "**Industry-code-only review leads:** 1" in markdown
    assert "Industry classification alone is not proof of biotech activity" in markdown
    assert "## Analysis coverage" in markdown
    assert "- Opportunity scores available: 0" in markdown
    assert "- Risk scores available: 0" in markdown
    assert "- Evidence-confidence values available: 0" in markdown
    assert "- Candidates without a validated signal card: 1" in markdown
    assert "- Clinical-trial review leads: 0" in markdown
    assert "Cash-runway statuses: NOT_AVAILABLE=1" in markdown
    assert "Dilution statuses: NOT_ASSESSED_NO_DOCUMENTED_INSTRUMENT_RECONCILIATION=1" in markdown

def test_empty_sec_lead_batch_does_not_mark_clinical_trials_source_success():
    from v36.clinical_enrichment import ClinicalTrialsEnrichment

    pipeline = SimpleNamespace(
        as_of="2026-12-28",
        issuers=(),
        warnings=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
        status="NO_REVIEW_LEADS",
        universe_count=0,
    )
    clinical = ClinicalTrialsEnrichment(
        studies=(),
        sponsor_matches=(),
        coverage=(),
        conflicted_study_ids=(),
        errors=(),
    )

    report = build_sec_biotech_report(
        pipeline, "2026-12-28", clinical_result=clinical
    )

    assert report["candidate_count"] == 0
    assert report["source_status"]["CLINICALTRIALS_GOV"] == (
        "NOT_APPLICABLE_NO_SEC_REVIEW_LEADS"
    )



def test_sic_only_evidence_claim_requires_source_provenance_before_filtering():
    row = _row("sec-cik-0000000001", ("INDUSTRY_CLASSIFICATION",))
    row.evidence_urls = ()

    pipeline = SimpleNamespace(
        as_of="2026-12-29",
        issuers=(row,),
        warnings=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
        status="SUCCESS",
        universe_count=1,
    )

    import pytest
    with pytest.raises(ValueError, match="verified SEC evidence requires at least one HTTPS evidence URL"):
        build_sec_biotech_report(pipeline, "2026-12-29")


def test_markdown_renders_candidate_runway_dilution_fda_trials_and_completeness():
    from v36.report import render_markdown

    pipeline = SimpleNamespace(
        as_of="2026-12-26",
        issuers=(_row("sec-cik-0000000001", ("PIPELINE_DISCLOSURE",)),),
        warnings=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "SUCCESS",
            "SEC_RECENT_FILINGS": "SUCCESS",
        },
        status="SUCCESS",
        universe_count=1,
    )
    report = build_sec_biotech_report(pipeline, "2026-12-26")
    candidate = report["candidates"][0]
    candidate["cash_runway"] = {
        "status": "ESTIMATED_HISTORICAL_RUN_RATE",
        "runway_months": "8.5",
        "cash_period_end": "2026-09-30",
        "reason": "Two period-aligned burn observations.",
    }
    candidate["dilution"] = {
        "status": "PARTIAL_RECONCILIATION",
        "summary": {
            "known_underlying_shares": 1250,
            "fully_diluted_shares": None,
            "limitations": ["Basic share count unavailable."],
        },
        "instruments": [],
    }
    candidate["fda_catalyst_status"] = "NOT_ASSESSED_NO_FDA_SOURCE_IN_PIPELINE"
    candidate["fda_catalysts"] = []
    candidate["clinical_trials"] = [{
        "nct_id": "NCT01234567",
        "title": "Example phase 2 study",
        "phase": ["PHASE2"],
        "overall_status": "RECRUITING",
        "primary_completion_date": "2027-04",
        "sponsor_attribution": "REVIEW_ONLY_NOT_CONFIRMED",
        "source_url": "https://clinicaltrials.gov/study/NCT01234567",
        "warning": "Verify legal sponsor entity.",
    }]
    candidate["analysis_completeness"] = {
        "scoring": "UNAVAILABLE",
        "cash_runway": "ASSESSED",
        "dilution": "PARTIAL_OR_UNAVAILABLE",
        "fda_catalysts": "NOT_ASSESSED",
        "clinical_trials": "SOURCE_COMPLETE",
    }

    markdown = render_markdown(report)

    assert "- Cash runway: status=ESTIMATED_HISTORICAL_RUN_RATE; months=8.5; cash period end=2026-09-30" in markdown
    assert "- Dilution reconciliation: PARTIAL_RECONCILIATION" in markdown
    assert "- Dilution fully_diluted_shares: UNKNOWN" in markdown
    assert "- FDA catalyst assessment: NOT_ASSESSED_NO_FDA_SOURCE_IN_PIPELINE" in markdown
    assert "NCT01234567: Example phase 2 study" in markdown
    assert "sponsor attribution=REVIEW_ONLY_NOT_CONFIRMED" in markdown
    assert "Verify legal sponsor entity." in markdown
    assert "- Analysis completeness: cash_runway=ASSESSED" in markdown



def test_report_validates_instrument_review_lead_cik_accession_and_review_only_status():
    row = _row(
        "sec-cik-0001831868",
        ("PIPELINE_DISCLOSURE",),
    )
    row.instrument_review_leads = ({
        "instrument_type": "WARRANT",
        "filing_form": "10-Q",
        "filing_date": "2026-11-12",
        "accession_number": "0001437749-26-036392",
        "source_url": (
            "https://www.sec.gov/Archives/edgar/data/1831868/"
            "000143774926036392/quarterly.htm"
        ),
        "excerpt": "Warrants to purchase shares; terms require review.",
        "status": "REVIEW_ONLY_NOT_RECONCILED",
    },)
    pipeline = SimpleNamespace(
        as_of="2026-12-29",
        issuers=(row,),
        warnings=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
        status="SUCCESS",
        universe_count=1,
    )

    report = build_sec_biotech_report(pipeline, "2026-12-29")

    lead = report["candidates"][0]["instrument_document_review_leads"][0]
    assert lead["instrument_type"] == "WARRANT"
    assert lead["status"] == "REVIEW_ONLY_NOT_RECONCILED"


def test_report_rejects_instrument_review_lead_with_mismatched_sec_accession_url():
    import pytest

    row = _row("sec-cik-0001831868", ("PIPELINE_DISCLOSURE",))
    row.instrument_review_leads = ({
        "instrument_type": "WARRANT",
        "filing_form": "10-Q",
        "filing_date": "2026-11-12",
        "accession_number": "0001437749-26-036392",
        "source_url": (
            "https://www.sec.gov/Archives/edgar/data/1831868/"
            "000143774926036393/quarterly.htm"
        ),
        "excerpt": "Warrants to purchase shares.",
        "status": "REVIEW_ONLY_NOT_RECONCILED",
    },)
    pipeline = SimpleNamespace(
        as_of="2026-12-29",
        issuers=(row,),
        warnings=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
        status="SUCCESS",
        universe_count=1,
    )

    with pytest.raises(ValueError, match="URL does not match issuer CIK and accession"):
        build_sec_biotech_report(pipeline, "2026-12-29")


def test_report_rejects_instrument_review_lead_that_claims_reconciled_status():
    import pytest

    row = _row("sec-cik-0001831868", ("PIPELINE_DISCLOSURE",))
    row.instrument_review_leads = ({
        "instrument_type": "WARRANT",
        "filing_form": "10-Q",
        "filing_date": "2026-11-12",
        "accession_number": "0001437749-26-036392",
        "source_url": (
            "https://www.sec.gov/Archives/edgar/data/1831868/"
            "000143774926036392/quarterly.htm"
        ),
        "excerpt": "Warrants to purchase shares.",
        "status": "RECONCILED",
    },)
    pipeline = SimpleNamespace(
        as_of="2026-12-29",
        issuers=(row,),
        warnings=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
        status="SUCCESS",
        universe_count=1,
    )

    with pytest.raises(ValueError, match="cannot claim reconciled dilution status"):
        build_sec_biotech_report(pipeline, "2026-12-29")


def test_sec_instrument_review_source_url_rejects_noncanonical_authority_and_suffixes():
    import pytest

    row = _row("sec-cik-0000000001", ("PIPELINE_DISCLOSURE",))
    valid_prefix = "https://www.sec.gov/Archives/edgar/data/1/000000000126000001/"
    base = {
        "instrument_type": "WARRANT",
        "filing_form": "8-K",
        "filing_date": "2026-12-29",
        "accession_number": "0000000001-26-000001",
        "excerpt": "Warrants may be exercised subject to the agreement.",
        "status": "REVIEW_ONLY_NOT_RECONCILED",
    }
    pipeline = SimpleNamespace(
        as_of="2026-12-29",
        issuers=(row,),
        warnings=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
        status="SUCCESS",
        universe_count=1,
    )

    for source_url in (
        valid_prefix + "filing.htm?download=1",
        valid_prefix + "filing.htm#section",
        "https://www.sec.gov:444" + valid_prefix[len("https://www.sec.gov"): ] + "filing.htm",
        valid_prefix + "%2e%2e/other.htm",
    ):
        row.instrument_review_leads = [{**base, "source_url": source_url}]
        with pytest.raises(ValueError, match="does not match issuer CIK and accession"):
            build_sec_biotech_report(pipeline, "2026-12-29")

    row.instrument_review_leads = [{**base, "source_url": valid_prefix + "filing.htm"}]
    report = build_sec_biotech_report(pipeline, "2026-12-29")
    assert report["candidates"][0]["instrument_document_review_leads"][0]["source_url"] == (
        valid_prefix + "filing.htm"
    )
