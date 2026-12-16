from datetime import date
import json

import pytest

from v36.report import build_scan_report, render_markdown, write_scan_report


def test_empty_report_is_not_mislabeled_as_successful_scan(tmp_path):
    report = build_scan_report("2026-12-16", [], {"SEC": "SUCCESS"})
    assert report["status"] == "NO_CANDIDATES"
    assert report["candidate_count"] == 0
    assert "not a successful biotech scan" in render_markdown(report)
    json_path, md_path = write_scan_report(report, tmp_path)
    assert json.loads(json_path.read_text()) == report
    assert md_path.exists()


def test_partial_report_preserves_unknowns_and_failed_sources():
    report = build_scan_report(
        "2026-12-16",
        [{
            "issuer_id": "sec-cik-0000000001",
            "legal_name": "Example Bio",
            "ticker": "EXB",
            "opportunity_score": None,
            "risk_score": 65,
            "evidence_confidence": 0.4,
            "data_coverage": 0.5,
            "rationale": "One verified pipeline disclosure; manual review required",
            "source_urls": ["https://www.sec.gov/Archives/example"],
            "runway_months": None,
            "dilution_status": "NOT_AVAILABLE",
        }],
        {"SEC": "SUCCESS", "ClinicalTrials.gov": "FAILED"},
        ["Clinical enrichment failed for one or more issuers"],
    )
    assert report["status"] == "PARTIAL_ANALYSIS"
    candidate = report["candidates"][0]
    assert candidate["opportunity_score"] is None
    assert candidate["runway_months"] is None
    assert candidate["dilution_status"] == "NOT_AVAILABLE"
    assert report["failed_sources"] == ["ClinicalTrials.gov"]


def test_candidate_order_and_serialization_are_deterministic():
    candidates = [
        {"issuer_id": "issuer-b", "opportunity_score": None, "risk_score": None},
        {"issuer_id": "issuer-a", "opportunity_score": 70, "risk_score": 30},
    ]
    first = build_scan_report("2026-12-16", candidates, {"SEC": "SUCCESS"})
    second = build_scan_report("2026-12-16", list(reversed(candidates)), {"SEC": "SUCCESS"})
    assert first == second
    assert [item["issuer_id"] for item in first["candidates"]] == ["issuer-a", "issuer-b"]


@pytest.mark.parametrize("as_of", ["2026-2-1", "2026-02-30", None])
def test_report_requires_canonical_calendar_date(as_of):
    with pytest.raises(ValueError, match="as_of"):
        build_scan_report(as_of, [], {})


def test_invalid_scores_are_rejected_instead_of_clamped():
    with pytest.raises(ValueError, match="opportunity_score"):
        build_scan_report("2026-12-16", [{
            "issuer_id": "issuer-a", "opportunity_score": 101,
        }], {})


def test_duplicate_issuer_rows_are_rejected():
    with pytest.raises(ValueError, match="unique"):
        build_scan_report("2026-12-16", [
            {"issuer_id": "issuer-a"},
            {"issuer_id": "issuer-a"},
        ], {})


def test_unknown_score_dimensions_force_partial_status_even_without_warnings():
    report = build_scan_report(
        "2026-12-16",
        [{"issuer_id": "issuer-a", "opportunity_score": None, "risk_score": None,
          "evidence_confidence": 0.0, "data_coverage": 0.0}],
        {"SEC": "SUCCESS"},
    )
    assert report["status"] == "PARTIAL_ANALYSIS"


def test_non_https_candidate_source_is_rejected():
    with pytest.raises(ValueError, match="source_urls"):
        build_scan_report(
            "2026-12-16",
            [{"issuer_id": "issuer-a", "source_urls": ["http://example.com"]}],
            {},
        )


def test_non_finite_scores_are_rejected_before_serialization():
    with pytest.raises(ValueError, match="finite"):
        build_scan_report("2026-12-16", [{
            "issuer_id": "issuer-a", "opportunity_score": float("nan"),
        }], {"SEC": "SUCCESS"})


def test_numeric_scores_without_sec_evidence_cannot_claim_complete_analysis():
    report = build_scan_report("2026-12-16", [{
        "issuer_id": "issuer-a",
        "opportunity_score": 70,
        "risk_score": 25,
        "evidence_confidence": 0.9,
        "data_coverage": 0.8,
        "rationale": "Evidence-backed rationale",
        "source_urls": ["https://www.sec.gov/Archives/example"],
    }], {"ClinicalTrials.gov": "SUCCESS"})
    assert report["status"] == "PARTIAL_ANALYSIS"


def test_numeric_scores_with_sec_status_but_no_candidate_evidence_are_partial():
    report = build_scan_report("2026-12-16", [{
        "issuer_id": "issuer-a",
        "opportunity_score": 70,
        "risk_score": 25,
        "evidence_confidence": 0.9,
        "data_coverage": 0.8,
        "rationale": "Rationale without evidence links",
    }], {"SEC": "SUCCESS"})
    assert report["status"] == "PARTIAL_ANALYSIS"


def test_https_source_with_embedded_credentials_is_rejected():
    with pytest.raises(ValueError, match="absolute HTTPS"):
        build_scan_report("2026-12-16", [{
            "issuer_id": "issuer-a",
            "source_urls": ["https://user:secret@sec.gov/filing"],
        }], {"SEC": "SUCCESS"})
