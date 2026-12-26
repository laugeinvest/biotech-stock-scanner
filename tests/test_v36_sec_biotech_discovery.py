from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from v36.adapters import AdapterBatch
from v36.issuers import Issuer, Listing
from v36.sec_biotech_discovery import discover_sec_biotech_leads
from v36.sec_submissions import SecFiling


def make_universe(*ids):
    issuers = tuple(
        Issuer(
            issuer_id=issuer_id,
            legal_name="Issuer " + issuer_id[-4:],
            domicile="ZZ",
            listings=(Listing("T" + str(index), "NASDAQ", "US", "USD", is_primary=True),),
        )
        for index, issuer_id in enumerate(ids)
    )
    return AdapterBatch(
        "SEC EDGAR company_tickers_exchange",
        "US",
        datetime(2026, 12, 17, tzinfo=timezone.utc),
        "https://www.sec.gov/files/company_tickers_exchange.json",
        issuers,
    )


class FakeSubmissions:
    def __init__(self, rows, primary_documents=None):
        self.rows = rows
        self.primary_documents = primary_documents or {}
        self.calls = []
        self.document_calls = []

    def fetch(self, cik):
        self.calls.append(cik)
        row = self.rows[cik]
        if isinstance(row, Exception):
            raise row
        values = dict(
            cik=cik,
            sic=row.get("sic"),
            sic_description=row.get("description"),
            source_url=f"https://data.sec.gov/submissions/CIK{cik}.json",
            skipped_primary_documents=row.get("skipped_primary_documents", 0),
        )
        if "recent_filings" in row:
            values["recent_filings"] = tuple(row["recent_filings"])
        return SimpleNamespace(**values)

    def fetch_primary_document(self, filing):
        self.document_calls.append(filing)
        result = self.primary_documents.get(filing.accession_number, b"")
        if isinstance(result, Exception):
            raise result
        return result


def test_sec_sic_creates_review_lead_with_official_source_and_no_name_guess():
    universe = make_universe("sec-cik-0000000001", "sec-cik-0000000002")
    client = FakeSubmissions({
        "0000000001": {"sic": "2836", "description": "Biological Products"},
        "0000000002": {"sic": "9999", "description": "Unknown industry"},
    })
    result = discover_sec_biotech_leads(universe, client, "2026-12-17")

    assert result.status == "SUCCESS"
    assert result.attempted_issuers == result.successful_issuers == 2
    assert len(result.evidence) == 1
    evidence = result.evidence[0]
    assert evidence.issuer_id == "sec-cik-0000000001"
    assert evidence.evidence_type == "INDUSTRY_CLASSIFICATION"
    assert evidence.source_url == "https://data.sec.gov/submissions/CIK0000000001.json"
    assert evidence.verified is True
    assert "not a definitive biotech classification" in evidence.detail
    assessments = {item.issuer_id: item for item in result.assessments}
    assert assessments["sec-cik-0000000001"].triage_status == "REVIEW"
    assert assessments["sec-cik-0000000002"].triage_status == "UNKNOWN"


def test_failed_issuer_lookup_is_partial_and_not_misclassified():
    universe = make_universe("sec-cik-0000000001", "sec-cik-0000000002")
    client = FakeSubmissions({
        "0000000001": {"sic": "2836"},
        "0000000002": RuntimeError("network unavailable"),
    })
    result = discover_sec_biotech_leads(universe, client, "2026-12-17")

    assert result.status == "PARTIAL"
    assert result.successful_issuers == 1
    assert result.failed_issuer_ids == ("sec-cik-0000000002",)
    assessments = {item.issuer_id: item for item in result.assessments}
    assert assessments["sec-cik-0000000002"].triage_status == "UNKNOWN"


@pytest.mark.parametrize("as_of", ["2026-2-1", "2026-02-30", None])
def test_as_of_must_be_canonical_date(as_of):
    with pytest.raises(ValueError, match="as_of"):
        discover_sec_biotech_leads(make_universe(), FakeSubmissions({}), as_of)


def test_non_sec_universe_is_rejected():
    batch = AdapterBatch(
        "Other source", "US", datetime(2026, 12, 17, tzinfo=timezone.utc),
        "https://example.org/universe", (),
    )
    with pytest.raises(ValueError, match="SEC"):
        discover_sec_biotech_leads(batch, FakeSubmissions({}), "2026-12-17")


@pytest.mark.parametrize(
    ("error", "expected_code"),
    [
        (ValueError("Invalid SEC accession number: SECRET-PAYLOAD"), "invalid_accession"),
        (ValueError("Unsafe SEC primary document name: ../SECRET"), "unsafe_primary_document"),
        (ValueError("SEC recent filing columns have inconsistent lengths"), "inconsistent_filing_columns"),
        (ValueError("SEC filing form must be a non-empty string"), "empty_filing_form"),
        (ValueError("unrecognized malformed payload SECRET"), "value_error_unclassified"),
    ],
)
def test_submissions_value_errors_use_safe_reason_codes_without_payload_echo(error, expected_code):
    universe = make_universe("sec-cik-0000000001")
    client = FakeSubmissions({"0000000001": error})
    result = discover_sec_biotech_leads(universe, client, "2026-12-17")
    warning = next(item for item in result.warnings if "SEC submissions lookup failed" in item)
    assert f"({expected_code})" in warning
    assert "SECRET" not in warning


def test_skipped_primary_document_rows_make_discovery_partial_but_keep_sic_evidence():
    universe = make_universe("sec-cik-0000000001")
    client = FakeSubmissions({
        "0000000001": {
            "sic": "2836",
            "description": "Biological Products",
            "skipped_primary_documents": 3,
        },
    })
    result = discover_sec_biotech_leads(universe, client, "2026-12-17")
    assert result.status == "PARTIAL"
    assert result.successful_issuers == 1
    assert len(result.evidence) == 1
    assert any("3 unsafe SEC primary-document row(s) skipped" in w for w in result.warnings)


def test_unsafe_primary_document_warnings_are_aggregated_with_bounded_issuer_sample():
    ids = tuple(f"sec-cik-{number:010d}" for number in range(1, 9))
    universe = make_universe(*ids)
    rows = {
        f"{number:010d}": {
            "sic": "2836",
            "description": "Biological Products",
            "skipped_primary_documents": number,
        }
        for number in range(1, 9)
    }
    result = discover_sec_biotech_leads(universe, FakeSubmissions(rows), "2026-12-19")

    warning_rows = [
        warning for warning in result.warnings
        if "unsafe SEC primary-document row(s) skipped" in warning
    ]
    assert len(warning_rows) == 1
    assert "36 unsafe SEC primary-document row(s) skipped across 8 issuer(s)" in warning_rows[0]
    assert "sec-cik-0000000001" in warning_rows[0]
    assert "sec-cik-0000000005" in warning_rows[0]
    assert "plus 3 more issuer(s)" in warning_rows[0]
    assert result.status == "PARTIAL"

@pytest.mark.parametrize("invalid_count", [True, -1, "1", None])
def test_invalid_skipped_primary_document_count_keeps_coverage_partial(invalid_count):
    universe = make_universe("sec-cik-0000000001")
    client = FakeSubmissions({
        "0000000001": {
            "sic": "2836",
            "description": "Biological Products",
            "skipped_primary_documents": invalid_count,
        },
    })

    result = discover_sec_biotech_leads(universe, client, "2026-12-19")

    assert result.status == "PARTIAL"
    assert result.successful_issuers == 1
    assert any(
        "invalid skipped-primary-document count" in warning
        for warning in result.warnings
    )


def test_noncanonical_issuer_id_produces_exactly_one_unknown_assessment():
    universe = make_universe("invalid-sec-issuer-id")
    result = discover_sec_biotech_leads(universe, FakeSubmissions({}), "2026-12-19")

    assert result.status == "FAILED"
    assert result.failed_issuer_ids == ("invalid-sec-issuer-id",)
    assert len(result.assessments) == 1
    assert result.assessments[0].issuer_id == "invalid-sec-issuer-id"
    assert result.assessments[0].triage_status == "UNKNOWN"


def test_missing_skipped_primary_document_count_is_unknown_and_partial():
    class MissingCoverageSubmissions(FakeSubmissions):
        def fetch(self, cik):
            row = super().fetch(cik)
            del row.skipped_primary_documents
            return row

    result = discover_sec_biotech_leads(
        make_universe("sec-cik-0000000001"),
        MissingCoverageSubmissions({"0000000001": {"sic": "2836"}}),
        "2026-12-20",
    )

    assert result.status == "PARTIAL"
    assert result.successful_issuers == 1
    assert any("invalid skipped-primary-document count" in warning for warning in result.warnings)


def _filing(cik="0000000001", form="10-Q", filing_date="2026-12-10"):
    return SecFiling(
        cik=cik,
        accession_number=f"{cik}-26-000001",
        form=form,
        filing_date=filing_date,
        primary_document="quarterly.htm",
        primary_doc_url=(
            f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
            f"{cik.replace('-', '')}26000001/quarterly.htm"
        ),
    )


def test_sic_review_lead_is_enriched_from_latest_sec_primary_filing():
    filing = _filing()
    client = FakeSubmissions(
        {"0000000001": {"sic": "2836", "recent_filings": [filing]}},
        {
            filing.accession_number: (
                b"<html><p>Our investigational antibody product candidate is in "
                b"Phase II clinical development for treatment of disease.</p></html>"
            )
        },
    )

    result = discover_sec_biotech_leads(
        make_universe("sec-cik-0000000001"), client, "2026-12-17"
    )

    types = {item.evidence_type for item in result.evidence}
    assert types == {"INDUSTRY_CLASSIFICATION", "PIPELINE_DISCLOSURE"}
    pipeline = next(item for item in result.evidence if item.evidence_type == "PIPELINE_DISCLOSURE")
    assert pipeline.source_url == filing.primary_doc_url
    assert pipeline.issuer_id == "sec-cik-0000000001"
    assert client.document_calls == [filing]
    assert result.status == "SUCCESS"


def test_primary_filing_failure_is_partial_and_does_not_upgrade_sic_to_biotech_proof():
    filing = _filing()
    client = FakeSubmissions(
        {"0000000001": {"sic": "2836", "recent_filings": [filing]}},
        {filing.accession_number: TimeoutError("network timeout")},
    )

    result = discover_sec_biotech_leads(
        make_universe("sec-cik-0000000001"), client, "2026-12-17"
    )

    assert result.status == "PARTIAL"
    assert [item.evidence_type for item in result.evidence] == ["INDUSTRY_CLASSIFICATION"]
    expected_warning = (
        f"SEC primary filing evidence unavailable for {filing.form} "
        f"filed {filing.filing_date} (timeouterror)"
    )
    assert any(expected_warning in item for item in result.warnings)


def test_primary_filing_fetch_is_limited_to_sic_review_leads():
    filing = _filing(cik="0000000001")
    client = FakeSubmissions({
        "0000000001": {"sic": "2836", "recent_filings": [filing]},
        "0000000002": {"sic": "9999", "recent_filings": [filing]},
    })

    discover_sec_biotech_leads(
        make_universe("sec-cik-0000000001", "sec-cik-0000000002"),
        client,
        "2026-12-17",
    )

    assert client.document_calls == [filing]


def test_primary_filing_review_uses_bounded_recent_window_when_latest_has_no_pipeline_evidence():
    from dataclasses import replace

    newest = _filing(filing_date="2026-12-10")
    earlier = replace(
        newest,
        accession_number="0000000001-26-000002",
        filing_date="2026-12-09",
    )
    third = replace(
        newest,
        accession_number="0000000001-26-000003",
        filing_date="2026-12-08",
    )
    fourth = replace(
        newest,
        accession_number="0000000001-26-000004",
        filing_date="2026-12-07",
    )
    client = FakeSubmissions(
        {
            "0000000001": {
                "sic": "2836",
                "recent_filings": [newest, earlier, third, fourth],
            }
        },
        {
            newest.accession_number: b"<html><p>Quarterly financial results.</p></html>",
            earlier.accession_number: (
                b"<html><p>Our investigational antibody product candidate is in "
                b"Phase II clinical development for treatment of disease.</p></html>"
            ),
            third.accession_number: b"<html><p>General corporate information.</p></html>",
        },
    )

    result = discover_sec_biotech_leads(
        make_universe("sec-cik-0000000001"), client, "2026-12-17"
    )

    pipeline = [
        item for item in result.evidence
        if item.evidence_type == "PIPELINE_DISCLOSURE"
    ]
    assert len(pipeline) == 1
    assert pipeline[0].source_url == earlier.primary_doc_url
    assert client.document_calls == [newest, earlier, third]
    assert fourth not in client.document_calls
    assert result.status == "SUCCESS"



def test_primary_filing_value_error_uses_stable_safe_reason_code():
    filing = _filing()
    client = FakeSubmissions(
        {"0000000001": {"sic": "2836", "recent_filings": [filing]}},
        {
            filing.accession_number: ValueError(
                "SEC filing HTML parser rejected malformed document: PRIVATE_PAYLOAD"
            )
        },
    )
    result = discover_sec_biotech_leads(
        make_universe("sec-cik-0000000001"), client, "2026-12-26"
    )
    warning = next(
        item for item in result.warnings
        if "SEC primary filing evidence unavailable" in item
    )
    assert warning.endswith("(html_parser_rejected)")
    assert "PRIVATE_PAYLOAD" not in warning
    assert result.status == "PARTIAL"
    assert [item.evidence_type for item in result.evidence] == [
        "INDUSTRY_CLASSIFICATION"
    ]
