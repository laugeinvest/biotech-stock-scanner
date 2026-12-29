from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from v36.clinical_enrichment import ClinicalIssuerCoverage, ClinicalTrialsEnrichment
from v36.clinical_trials import ClinicalStudyLead, SponsorMatch
from v36.sec_biotech_report import build_sec_biotech_report
from v36.sec_cash_runway import CashRunwayAssessment


def pipeline(rows=(), warnings=(), source_status=None):
    return SimpleNamespace(
        as_of="2026-12-17",
        issuers=tuple(rows),
        warnings=tuple(warnings),
        source_status=source_status or {"SEC_SUBMISSIONS_DISCOVERY": "SUCCESS", "SEC_COMPANYFACTS": "SUCCESS", "SEC_RECENT_FILINGS": "SUCCESS"},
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
        verified_evidence_types=("OFFICIAL_COMPANY_DESCRIPTION",),
        independent_verified_sources=1,
        evidence_details=({
            "evidence_type": "OFFICIAL_COMPANY_DESCRIPTION",
            "source_url": "https://www.sec.gov/Archives/edgar/data/1/filing.htm",
            "observed_on": "2026-12-17",
            "detail": "Issuer filing describes its therapeutic development business.",
        },),
    )


def test_empty_pipeline_is_explicitly_not_a_biotech_analysis():
    report = build_sec_biotech_report(pipeline(), "2026-12-17")
    assert report["status"] == "NO_CANDIDATES"
    assert report["candidate_count"] == 0
    assert report["source_status"]["CLINICALTRIALS_GOV"] == "NOT_ATTEMPTED"
    assert report["source_status"]["SEC"] == "SUCCESS"




def test_complete_sec_discovery_with_no_review_leads_is_not_partial():
    result = pipeline(
        rows=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
    )
    result.status = "NO_REVIEW_LEADS"
    result.universe_count = 7803
    report = build_sec_biotech_report(result, "2026-12-17")
    assert report["candidate_count"] == 0
    assert report["source_status"]["SEC"] == "SUCCESS"
    assert report["status"] == "NO_CANDIDATES"


def test_empty_sec_universe_is_not_mistaken_for_completed_negative_discovery():
    result = pipeline(
        rows=(),
        source_status={
            "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
            "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
            "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
        },
    )
    result.status = "NO_REVIEW_LEADS"
    result.universe_count = 0
    report = build_sec_biotech_report(result, "2026-12-17")
    assert report["source_status"]["SEC"] == "PARTIAL"
    assert report["status"] == "PARTIAL_ANALYSIS"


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
    assert candidate["data_coverage"] == pytest.approx(4 / 7)
    assert candidate["source_coverage"]["available_domains"] == 4
    assert candidate["source_coverage"]["total_domains"] == 7
    assert candidate["source_coverage"]["components"]["clinical_trials_source"] is True
    assert candidate["source_coverage"]["components"]["fda_catalyst_assessment"] is False
    assert candidate["score_status"] == "NOT_AVAILABLE_NO_VALIDATED_SIGNAL_CARD"
    assert candidate["fda_catalysts"] == []
    assert candidate["fda_catalyst_status"] == "NOT_ASSESSED_NO_FDA_SOURCE_IN_PIPELINE"
    assert candidate["dilution"]["status"] == "NOT_ASSESSED_NO_DOCUMENTED_INSTRUMENT_RECONCILIATION"
    assert candidate["dilution"]["instruments"] == []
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



def test_report_includes_only_matching_validated_intelligence_card():
    from v36.models import IntelligenceCard, Signal, EvidenceLevel, EvidenceRef

    card = IntelligenceCard(
        issuer_id="sec-cik-0000000001",
        ticker="EXMP",
        as_of="2026-12-17",
        opportunity_score=72.0,
        risk_score=35.0,
        evidence_confidence=0.85,
        data_coverage=0.75,
        signals=(Signal(
            name="clinical_momentum",
            value=80.0,
            direction="POSITIVE",
            evidence_level=EvidenceLevel.VERIFIED,
            confidence=0.9,
            rationale="Fixture-backed verified signal",
            evidence=(EvidenceRef(
                source="SEC filing fixture",
                url="https://www.sec.gov/Archives/edgar/data/1/fixture.htm",
                retrieved_at="2026-12-17T00:00:00+00:00",
            ),),
            as_of="2026-12-17",
        ),),
    )
    report = build_sec_biotech_report(
        pipeline((issuer_row(),)), "2026-12-17",
        intelligence_cards={"sec-cik-0000000001": card},
    )
    candidate = report["candidates"][0]
    assert candidate["opportunity_score"] == 72.0
    assert candidate["risk_score"] == 35.0
    assert candidate["evidence_confidence"] == 0.85
    assert candidate["data_coverage"] == 0.75
    assert candidate["score_status"] == "VALIDATED_INTELLIGENCE_CARD"
    assert candidate["intelligence_card"]["signals"][0]["name"] == "clinical_momentum"
    assert report["status"] == "PARTIAL_ANALYSIS"  # trial coverage remains unattempted



def test_source_coverage_is_measured_without_fabricating_confidence_or_scores():
    report = build_sec_biotech_report(pipeline((issuer_row(),)), "2026-12-17")
    candidate = report["candidates"][0]
    assert candidate["data_coverage"] == pytest.approx(3 / 7)
    assert candidate["evidence_confidence"] is None
    assert candidate["opportunity_score"] is None
    assert candidate["risk_score"] is None
    assert candidate["source_coverage"]["components"] == {
        "biotech_evidence": True,
        "companyfacts": True,
        "recent_filings": True,
        "cash_runway_assessment": False,
        "clinical_trials_source": False,
        "fda_catalyst_assessment": False,
        "instrument_dilution_reconciliation": False,
    }
    assert candidate["source_coverage"]["method"] == (
        "available_source_domains_divided_by_7; availability_only_not_quality"
    )


def test_source_coverage_does_not_count_empty_filings_or_unknown_runway():
    row = issuer_row()
    row.recent_filings = ()
    row.cash_runway = CashRunwayAssessment("UNKNOWN", None, None, None, None, (), (), "insufficient facts")
    candidate = build_sec_biotech_report(pipeline((row,)), "2026-12-17")["candidates"][0]
    assert candidate["source_coverage"]["components"]["recent_filings"] is False
    assert candidate["source_coverage"]["components"]["cash_runway_assessment"] is False
    assert candidate["data_coverage"] == pytest.approx(2 / 7)


def test_source_coverage_counts_known_runway_but_not_empty_filings():
    row = issuer_row()
    row.recent_filings = ()
    row.cash_runway = CashRunwayAssessment("ESTIMATED_HISTORICAL_RUN_RATE", Decimal("1000"), Decimal("10"), Decimal("8.5"), "2026-09-30", ("2026-06-30", "2026-09-30"), (), "fixture-backed")
    candidate = build_sec_biotech_report(pipeline((row,)), "2026-12-17")["candidates"][0]
    assert candidate["source_coverage"]["components"]["recent_filings"] is False
    assert candidate["source_coverage"]["components"]["cash_runway_assessment"] is True
    assert candidate["data_coverage"] == pytest.approx(3 / 7)


def test_report_rejects_card_for_different_issuer_or_date():
    from v36.models import IntelligenceCard

    card = IntelligenceCard(
        issuer_id="sec-cik-0000000002", ticker="OTHER",
        as_of="2026-12-17", opportunity_score=None, risk_score=None,
        evidence_confidence=0.0, data_coverage=0.0,
    )
    with pytest.raises(ValueError, match="issuer IDs absent"):
        build_sec_biotech_report(
            pipeline((issuer_row(),)), "2026-12-17",
            intelligence_cards={"sec-cik-0000000002": card},
        )

    wrong_date = IntelligenceCard(
        issuer_id="sec-cik-0000000001", ticker="EXMP",
        as_of="2026-12-16", opportunity_score=None, risk_score=None,
        evidence_confidence=0.0, data_coverage=0.0,
    )
    with pytest.raises(ValueError, match="date must match"):
        build_sec_biotech_report(
            pipeline((issuer_row(),)), "2026-12-17",
            intelligence_cards={"sec-cik-0000000001": wrong_date},
        )



def test_report_rejects_untyped_intelligence_card_even_when_attributes_match():
    card = SimpleNamespace(
        issuer_id="sec-cik-0000000001",
        ticker="EXMP",
        as_of="2026-12-17",
        opportunity_score=72.0,
        risk_score=35.0,
        evidence_confidence=0.85,
        data_coverage=0.75,
        signals=(),
        warnings=(),
        methodology_version="v36.0.0",
    )
    with pytest.raises(TypeError, match="validated IntelligenceCard"):
        build_sec_biotech_report(
            pipeline((issuer_row(),)), "2026-12-17",
            intelligence_cards={"sec-cik-0000000001": card},
        )



def test_report_rejects_card_whose_payload_issuer_differs_from_mapping_key():
    from v36.models import IntelligenceCard

    card = IntelligenceCard(
        issuer_id="sec-cik-0000000002",
        ticker="OTHER",
        as_of="2026-12-17",
        opportunity_score=10.0,
        risk_score=90.0,
        evidence_confidence=0.5,
        data_coverage=0.5,
    )
    with pytest.raises(ValueError, match="key must match its issuer_id"):
        build_sec_biotech_report(
            pipeline((issuer_row(),)),
            "2026-12-17",
            intelligence_cards={"sec-cik-0000000001": card},
        )


def test_markdown_renders_null_confidence_and_coverage_as_unknown():
    from v36.report import render_markdown

    report = build_sec_biotech_report(pipeline((issuer_row(),)), "2026-12-17")
    markdown = render_markdown(report)
    assert "- Evidence confidence: UNKNOWN" in markdown
    assert "- Data coverage: 0.42857142857142855" in markdown
    assert "- Evidence confidence: None" not in markdown
    assert "- Data coverage: None" not in markdown


def test_sec_aggregate_status_is_partial_when_recent_filings_stage_is_missing():
    report = build_sec_biotech_report(
        pipeline(
            (issuer_row(),),
            source_status={
                "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
                "SEC_COMPANYFACTS": "SUCCESS",
                "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
            },
        ),
        "2026-12-17",
    )
    assert report["source_status"]["SEC"] == "PARTIAL"
    assert report["status"] == "PARTIAL_ANALYSIS"


def test_sec_aggregate_status_is_failed_when_recent_filings_stage_failed():
    report = build_sec_biotech_report(
        pipeline(
            (issuer_row(),),
            source_status={
                "SEC_SUBMISSIONS_DISCOVERY": "SUCCESS",
                "SEC_COMPANYFACTS": "SUCCESS",
                "SEC_RECENT_FILINGS": "FAILED",
            },
        ),
        "2026-12-17",
    )
    assert report["source_status"]["SEC"] == "FAILED"
    assert report["status"] == "PARTIAL_ANALYSIS"


def test_empty_failed_sec_intake_is_not_reported_as_no_candidates():
    report = build_sec_biotech_report(
        pipeline(
            rows=(),
            source_status={
                "SEC_SUBMISSIONS_DISCOVERY": "FAILED",
                "SEC_COMPANYFACTS": "NOT_ATTEMPTED",
                "SEC_RECENT_FILINGS": "NOT_ATTEMPTED",
            },
        ),
        "2026-12-17",
    )
    assert report["candidate_count"] == 0
    assert report["source_status"]["SEC"] == "FAILED"
    assert report["status"] == "PARTIAL_ANALYSIS"


def test_report_preserves_verified_biotech_evidence_summary_in_candidate_rationale():
    row = issuer_row()
    row.verified_evidence_types = ("PIPELINE_DISCLOSURE",)
    row.independent_verified_sources = 1
    report = build_sec_biotech_report(pipeline((row,)), "2026-12-17")
    candidate = report["candidates"][0]
    assert candidate["verified_evidence_types"] == ["PIPELINE_DISCLOSURE"]
    assert candidate["independent_verified_sources"] == 1
    assert "Verified SEC evidence categories: PIPELINE_DISCLOSURE" in candidate["rationale"]


def test_report_keeps_missing_biotech_evidence_summary_explicitly_unknown():
    row = issuer_row()
    row.verified_evidence_types = ()
    row.independent_verified_sources = 0
    row.evidence_details = ()
    report = build_sec_biotech_report(pipeline((row,)), "2026-12-17")
    assert report["candidate_count"] == 0
    assert report["review_lead_count"] == 1


def test_report_integrates_only_documented_instrument_records_into_dilution_summary():
    from v36.models import DilutionInstrument

    instrument = DilutionInstrument(
        instrument_type="warrant",
        quantity=1250,
        strike_price=Decimal("1.25"),
        currency="USD",
        expiry=__import__("datetime").date(2027, 12, 31),
        source_url="https://www.sec.gov/Archives/edgar/data/1/warrant-exhibit.htm",
        verified=True,
        instrument_id="warrant-2026-01",
        underlying_security="common_stock",
        exercise_style="cash",
        cashless_exercise=False,
    )
    report = build_sec_biotech_report(
        pipeline((issuer_row(),)),
        "2026-12-17",
        dilution_instruments={"sec-cik-0000000001": (instrument,)},
        basic_shares={"sec-cik-0000000001": 10000},
    )
    candidate = report["candidates"][0]
    assert candidate["dilution"]["status"] == "GROSS_SHARE_LEDGER_COMPLETE"
    assert candidate["dilution"]["summary"]["known_underlying_shares"] == 1250
    assert candidate["dilution"]["summary"]["fully_diluted_shares"] == 11250
    assert candidate["dilution"]["instruments"][0]["instrument_id"] == "warrant-2026-01"
    assert instrument.source_url in candidate["source_urls"]
    assert candidate["source_coverage"]["components"]["instrument_dilution_reconciliation"] is True
    assert candidate["source_coverage"]["available_domains"] == 4


def test_report_keeps_unverified_instrument_reconciliation_partial():
    from v36.models import DilutionInstrument

    instrument = DilutionInstrument(
        instrument_type="warrant", quantity=1250, strike_price=Decimal("1.25"),
        currency="USD", expiry=None,
        source_url="https://www.sec.gov/Archives/edgar/data/1/warrant-exhibit.htm",
        verified=False, instrument_id="warrant-unverified",
        cashless_exercise=False,
    )
    report = build_sec_biotech_report(
        pipeline((issuer_row(),)), "2026-12-17",
        dilution_instruments={"sec-cik-0000000001": (instrument,)},
        basic_shares={"sec-cik-0000000001": 10000},
    )
    dilution = report["candidates"][0]["dilution"]
    assert dilution["status"] == "PARTIAL_RECONCILIATION"
    assert dilution["summary"]["fully_diluted_shares"] is None
    assert any("not verified" in item for item in dilution["summary"]["limitations"])
    candidate = report["candidates"][0]
    assert candidate["source_coverage"]["components"]["instrument_dilution_reconciliation"] is False
    assert candidate["source_coverage"]["available_domains"] == 3


def test_report_rejects_directly_constructed_scored_card_without_evidence():
    from v36.models import IntelligenceCard, Signal, EvidenceLevel

    card = IntelligenceCard(
        issuer_id="sec-cik-0000000001",
        ticker="EXMP",
        as_of="2026-12-17",
        opportunity_score=99.0,
        risk_score=1.0,
        evidence_confidence=1.0,
        data_coverage=1.0,
        signals=(Signal(
            name="clinical_momentum",
            value=100.0,
            direction="POSITIVE",
            evidence_level=EvidenceLevel.VERIFIED,
            confidence=1.0,
            rationale="Unsubstantiated direct-card injection",
            as_of="2026-12-17",
        ),),
    )
    with pytest.raises(ValueError, match="requires known direction and HTTPS evidence"):
        build_sec_biotech_report(
            pipeline((issuer_row(),)), "2026-12-17",
            intelligence_cards={"sec-cik-0000000001": card},
        )


def test_scoring_card_retains_risk_signal_provenance_for_report_validation():
    from v36.models import EvidenceRef, Signal, EvidenceLevel
    from v36.scoring import build_intelligence_card

    opportunity = [Signal(
        name="clinical_momentum", value=90.0, direction="POSITIVE",
        evidence_level=EvidenceLevel.VERIFIED, confidence=0.9,
        evidence=(EvidenceRef("SEC", "https://www.sec.gov/Archives/edgar/data/1/a.htm",
                              "2026-12-17T00:00:00+00:00"),),
        as_of="2026-12-17",
    )]
    risk = [Signal(
        name="cash_burn", value=70.0, direction="NEGATIVE",
        evidence_level=EvidenceLevel.VERIFIED, confidence=0.8,
        evidence=(EvidenceRef("SEC", "https://www.sec.gov/Archives/edgar/data/1/b.htm",
                              "2026-12-17T00:00:00+00:00"),),
        as_of="2026-12-17",
    )]
    card = build_intelligence_card(
        "sec-cik-0000000001", "EXMP", "2026-12-17", opportunity, risk,
        weights={"clinical_momentum": 1.0},
        minimum_coverage=0.5,
    )
    assert {signal.name for signal in card.signals} == {"clinical_momentum", "cash_burn"}


def test_boolean_independent_source_count_is_not_biotech_evidence_coverage():
    row = issuer_row()
    row.verified_evidence_types = ("PIPELINE_DISCLOSURE",)
    row.independent_verified_sources = True

    candidate = build_sec_biotech_report(
        pipeline((row,)), "2026-12-17"
    )["candidates"][0]

    assert candidate["source_coverage"]["components"]["biotech_evidence"] is False
    assert candidate["source_coverage"]["available_domains"] == 2


def test_verified_biotech_evidence_without_source_url_is_rejected():
    row = issuer_row()
    row.evidence_urls = ()
    row.verified_evidence_types = ("INDUSTRY_CLASSIFICATION",)
    row.independent_verified_sources = 1

    with pytest.raises(ValueError, match="requires at least one HTTPS evidence URL"):
        build_sec_biotech_report(pipeline((row,)), "2026-12-17")


def test_non_https_biotech_evidence_source_is_rejected():
    row = issuer_row()
    row.evidence_urls = ("http://example.com/evidence",)
    row.verified_evidence_types = ("INDUSTRY_CLASSIFICATION",)
    row.independent_verified_sources = 1

    with pytest.raises(ValueError, match="requires HTTPS source URLs"):
        build_sec_biotech_report(pipeline((row,)), "2026-12-17")



def test_sic_industry_classification_does_not_count_as_biotech_specific_coverage():
    row = issuer_row()
    row.verified_evidence_types = ("INDUSTRY_CLASSIFICATION",)
    row.independent_verified_sources = 1

    report = build_sec_biotech_report(pipeline((row,)), "2026-12-17")
    assert report["candidate_count"] == 0
    assert report["review_lead_count"] == 1


def test_pipeline_disclosure_counts_as_biotech_specific_coverage():
    row = issuer_row()
    row.verified_evidence_types = ("PIPELINE_DISCLOSURE",)
    row.independent_verified_sources = 1

    candidate = build_sec_biotech_report(
        pipeline((row,)), "2026-12-17"
    )["candidates"][0]

    assert candidate["source_coverage"]["components"]["biotech_evidence"] is True
    assert candidate["source_coverage"]["available_domains"] == 3
    assert candidate["data_coverage"] == pytest.approx(3 / 7)


def test_report_exposes_analysis_completeness_without_inventing_scores():
    report = build_sec_biotech_report(pipeline((issuer_row(),)), "2026-12-17")
    candidate = report["candidates"][0]

    assert candidate["analysis_completeness"] == {
        "scoring": "UNAVAILABLE",
        "cash_runway": "NOT_AVAILABLE",
        "dilution": "PARTIAL_OR_UNAVAILABLE",
        "fda_catalysts": "NOT_ASSESSED",
        "clinical_trials": "PARTIAL_OR_UNAVAILABLE",
    }
    assert report["analysis_completeness_counts"] == {
        "scoring_complete": 0,
        "scoring_unavailable": 1,
        "runway_assessed": 0,
        "dilution_reconciled": 0,
        "fda_assessed": 0,
        "clinical_source_complete": 0,
    }
    assert candidate["opportunity_score"] is None
    assert candidate["risk_score"] is None
