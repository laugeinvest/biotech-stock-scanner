from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from v36.adapters import AdapterBatch
from v36.issuers import Issuer, Listing
from v36.sec_xbrl import SecXbrlFact
from v36.sec_submissions import SecFiling
from v36.sec_biotech_pipeline import run_sec_biotech_enrichment


def universe():
    issuer = Issuer(
        issuer_id="sec-cik-0000000001",
        legal_name="Example Therapeutics",
        domicile="ZZ",
        listings=(Listing("EXM", "NASDAQ", "US", "USD", is_primary=True),),
    )
    return AdapterBatch(
        "SEC EDGAR company_tickers_exchange", "US",
        datetime(2026, 12, 17, tzinfo=timezone.utc),
        "https://www.sec.gov/files/company_tickers_exchange.json",
        (issuer,),
    )


def xbrl_fact(concept, value, start, end, filed):
    return SecXbrlFact(
        cik="0000000001", taxonomy="us-gaap", concept=concept, label=concept,
        value=Decimal(str(value)), unit="USD", start=start, end=end,
        form="10-Q", filed=filed, accession_number=f"acc-{filed}", frame=None,
        source_url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json",
        retrieved_at=datetime(2026, 12, 17, tzinfo=timezone.utc),
    )


def runway_facts():
    return (
        xbrl_fact("CashAndCashEquivalentsAtCarryingValue", 12_000_000, None,
                  "2026-09-30", "2026-11-05"),
        xbrl_fact("NetCashProvidedByUsedInOperatingActivities", -3_000_000,
                  "2026-04-01", "2026-06-30", "2026-08-01"),
        xbrl_fact("NetCashProvidedByUsedInOperatingActivities", -3_600_000,
                  "2026-07-01", "2026-09-30", "2026-11-05"),
    )


class Submissions:
    def __init__(self, fail=False, skipped_primary_documents=0):
        self.fail = fail
        self.skipped_primary_documents = skipped_primary_documents
        self.calls = 0

    def fetch(self, cik):
        self.calls += 1
        if self.fail:
            raise OSError("offline")
        filing = SecFiling(
            cik=cik,
            form="10-Q", filing_date="2026-11-10",
            accession_number=f"{cik}-26-000001",
            primary_document="a.htm",
            primary_doc_url=(
                f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                f"{cik}26000001/a.htm"
            ),
        )
        return SimpleNamespace(
            cik=cik, sic="2836", sic_description="Biological Products",
            source_url=f"https://data.sec.gov/submissions/CIK{cik}.json",
            recent_filings=(filing,),
            skipped_primary_documents=self.skipped_primary_documents,
        )

    def fetch_primary_document(self, filing):
        # This fixture supplies an explicit, source-linked development disclosure;
        # SIC alone remains insufficient to create a biotech analysis candidate.
        assert isinstance(filing, SecFiling)
        return (b"<html><p>Our pipeline includes a Phase 1 drug candidate "
                b"for treatment of a rare disease.</p></html>")


class Facts:
    def __init__(self, fail=False, values=None):
        self.fail = fail
        self.values = runway_facts() if values is None else values
        self.calls = []

    def fetch(self, cik):
        self.calls.append(cik)
        if self.fail:
            raise TimeoutError("facts timeout")
        return self.values


def test_pipeline_enriches_review_lead_and_calculates_runway_from_sec_xbrl():
    submissions, facts = Submissions(), Facts()
    result = run_sec_biotech_enrichment(
        universe(), submissions, facts, "2026-12-17"
    )
    assert result.status == "SUCCESS"
    assert result.universe_count == 1
    assert result.enriched_count == 1
    row = result.issuers[0]
    assert row.triage_status == "REVIEW"
    assert row.verified_evidence_types == ("INDUSTRY_CLASSIFICATION", "PIPELINE_DISCLOSURE")
    assert row.independent_verified_sources == 1
    assert row.companyfacts_count == 3
    assert row.companyfacts_facts == runway_facts()
    assert row.companyfacts_url == "https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json"
    assert row.cash_runway.status == "ESTIMATED_HISTORICAL_RUN_RATE"
    assert row.cash_runway.runway_months is not None
    assert row.cash_runway.source_urls == (
        "https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json",
    )
    assert row.recent_filings[0]["form"] == "10-Q"
    assert row.recent_filings[0]["url"].startswith("https://www.sec.gov/")
    assert row.financing_review_leads[0]["form"] == "10-Q"
    assert row.financing_review_leads[0]["category"] == "QUARTERLY_CAPITAL_REVIEW"
    assert row.financing_review_leads[0]["source_url"] == row.recent_filings[0]["url"]
    assert facts.calls == ["0000000001"]
    assert submissions.calls == 1  # discovery result is reused; no duplicate SEC request


def test_companyfacts_fetch_failure_is_separate_from_runway_failure():
    result = run_sec_biotech_enrichment(
        universe(), Submissions(), Facts(fail=True), "2026-12-17"
    )
    assert result.status == "PARTIAL"
    row = result.issuers[0]
    assert row.companyfacts_count is None
    assert row.companyfacts_url is None
    assert row.cash_runway is None
    assert row.recent_filings is not None
    assert "companyfacts unavailable" in row.warnings[0]


def test_runway_stays_unknown_when_companyfacts_have_no_sufficient_periods():
    facts = Facts(values=(runway_facts()[0],))
    result = run_sec_biotech_enrichment(
        universe(), Submissions(), facts, "2026-12-17"
    )
    assert result.status == "SUCCESS"
    assert result.issuers[0].cash_runway.status == "UNKNOWN"
    assert result.issuers[0].cash_runway.runway_months is None
    assert result.source_status["SEC_CASH_RUNWAY"] == "UNKNOWN"


def test_runway_assessment_exception_is_not_misreported_as_companyfacts_failure(monkeypatch):
    import v36.sec_biotech_pipeline as pipeline

    def broken_assessment(*_args):
        raise ValueError("invalid derived observation")

    monkeypatch.setattr(pipeline, "assess_cash_runway", broken_assessment)
    result = pipeline.run_sec_biotech_enrichment(
        universe(), Submissions(), Facts(), "2026-12-17"
    )
    row = result.issuers[0]
    assert result.status == "SUCCESS"
    assert row.companyfacts_count == 3
    assert row.companyfacts_url is not None
    assert row.cash_runway.status == "UNKNOWN"
    assert row.cash_runway.runway_months is None
    assert row.status == "SUCCESS"
    assert result.source_status["SEC_COMPANYFACTS"] == "SUCCESS"
    assert result.source_status["SEC_CASH_RUNWAY"] == "UNKNOWN"
    assert any("cash runway assessment unavailable" in warning for warning in row.warnings)


def test_empty_universe_is_not_reported_as_successful_scan():
    empty = AdapterBatch(
        "SEC EDGAR company_tickers_exchange", "US",
        datetime(2026, 12, 17, tzinfo=timezone.utc),
        "https://www.sec.gov/files/company_tickers_exchange.json", (),
    )
    result = run_sec_biotech_enrichment(empty, Submissions(), Facts(), "2026-12-17")
    assert result.status == "PARTIAL"
    assert result.discovery_status == "EMPTY_UNIVERSE"
    assert result.source_status["SEC_SUBMISSIONS_DISCOVERY"] == "EMPTY_UNIVERSE"
    assert result.enriched_count == 0
    assert result.source_status["SEC_COMPANYFACTS"] == "NOT_ATTEMPTED"
    assert result.source_status["SEC_CASH_RUNWAY"] == "NOT_ATTEMPTED"

def test_companyfacts_observations_with_mismatched_cik_are_rejected_and_not_retained():
    from dataclasses import replace

    mismatched = tuple(replace(item, cik="0000000002") for item in runway_facts())
    result = run_sec_biotech_enrichment(
        universe(), Submissions(), Facts(values=mismatched), "2026-12-17"
    )
    row = result.issuers[0]
    assert result.status == "PARTIAL"
    assert row.companyfacts_count is None
    assert row.companyfacts_facts is None
    assert row.cash_runway is None
    assert any("CIK mismatch" in warning for warning in row.warnings)



def test_companyfacts_error_warning_does_not_leak_arbitrary_exception_text():
    class SensitiveFacts(Facts):
        def fetch(self, cik):
            raise ValueError("private response payload must not appear in report")

    result = run_sec_biotech_enrichment(
        universe(), Submissions(), SensitiveFacts(), "2026-12-17"
    )
    row = result.issuers[0]
    assert result.status == "PARTIAL"
    assert any("companyfacts unavailable (ValueError)" in warning for warning in row.warnings)
    assert all("private response payload" not in warning for warning in row.warnings)


def test_sec_pipeline_output_composes_into_report_without_inventing_scores():
    from v36.sec_biotech_report import build_sec_biotech_report

    result = run_sec_biotech_enrichment(
        universe(), Submissions(), Facts(), "2026-12-17"
    )
    report = build_sec_biotech_report(result, "2026-12-17")

    assert report["candidate_count"] == 1
    candidate = report["candidates"][0]
    assert candidate["issuer_id"] == "sec-cik-0000000001"
    assert candidate["verified_evidence_types"] == ["INDUSTRY_CLASSIFICATION", "PIPELINE_DISCLOSURE"]
    assert candidate["independent_verified_sources"] == 1
    assert "Verified SEC evidence categories: INDUSTRY_CLASSIFICATION, PIPELINE_DISCLOSURE" in candidate["rationale"]
    assert "Independent verified source domains: 1" in candidate["rationale"]
    assert candidate["recent_filings"][0]["form"] == "10-Q"
    assert candidate["financing_review_leads"][0]["form"] == "10-Q"
    assert candidate["financing_review_leads"][0]["category"] == "QUARTERLY_CAPITAL_REVIEW"
    assert candidate["financing_review_leads"][0]["source_url"] == candidate["recent_filings"][0]["url"]
    assert candidate["cash_runway"]["status"] == "ESTIMATED_HISTORICAL_RUN_RATE"
    assert candidate["opportunity_score"] is None
    assert candidate["risk_score"] is None
    assert candidate["evidence_confidence"] is None
    assert candidate["data_coverage"] == pytest.approx(3 / 7)
    assert candidate["source_coverage"]["available_domains"] == 3
    assert candidate["source_coverage"]["components"]["cash_runway_assessment"] is True
    assert candidate["score_status"] == "NOT_AVAILABLE_NO_VALIDATED_SIGNAL_CARD"
    assert report["source_status"]["SEC"] == "SUCCESS"
    assert report["source_status"]["CLINICALTRIALS_GOV"] == "NOT_ATTEMPTED"
    assert report["status"] == "PARTIAL_ANALYSIS"



def test_bounded_issuer_batch_is_explicitly_partial_when_universe_is_truncated():
    from dataclasses import replace

    first = universe()
    second_issuer = replace(
        first.issuers[0],
        issuer_id="sec-cik-0000000002",
        legal_name="Second Example Therapeutics",
        listings=(Listing("EX2", "NASDAQ", "US", "USD", is_primary=True),),
    )
    bounded = AdapterBatch(
        first.source_name, first.market, first.retrieved_at, first.source_url,
        (first.issuers[0], second_issuer), first.warnings,
    )

    result = run_sec_biotech_enrichment(
        bounded, Submissions(), Facts(), "2026-12-17", max_issuers=1
    )

    assert result.universe_count == 2
    assert result.enriched_count == 1
    assert result.status == "PARTIAL"
    assert result.discovery_status == "PARTIAL"
    assert any("skipped by deterministic max_issuers bound" in warning
               for warning in result.warnings)


def test_one_command_runner_writes_dated_json_and_markdown_from_composed_pipeline(tmp_path):
    from v36_sec_biotech_scan import run_scan

    class ClinicalStub:
        def __init__(self):
            self.calls = []

        def search_issuer(self, issuer, **_kwargs):
            self.calls.append(issuer.issuer_id)
            return (), (), ()

    clinical = ClinicalStub()
    report, json_path, markdown_path = run_scan(
        universe(), Submissions(), Facts(), clinical,
        "2026-12-17", tmp_path,
    )

    assert json_path.name == "v36_us_sec_biotech_2026-12-17.json"
    assert markdown_path.name == "v36_us_sec_biotech_2026-12-17.md"
    assert json_path.is_file() and markdown_path.is_file()
    candidate = report["candidates"][0]
    assert candidate["legal_name"] == "Example Therapeutics"
    assert candidate["listings"][0]["ticker"] == "EXM"
    # The report's top-level display ticker must come only from one primary listing.
    assert candidate["ticker"] == "EXM"
    assert candidate["opportunity_score"] is None
    assert candidate["risk_score"] is None
    assert candidate["cash_runway"]["status"] == "ESTIMATED_HISTORICAL_RUN_RATE"
    # SIC/industry classification alone is not biotech-specific evidence and
    # must not trigger sponsor-name queries or be reported as trial coverage.
    assert clinical.calls == ["sec-cik-0000000001"]
    assert report["source_status"]["CLINICALTRIALS_GOV"] == "SUCCESS"
    assert report["candidates"][0]["source_coverage"]["components"]["clinical_trials_source"] is True
    assert report["status"] == "PARTIAL_ANALYSIS"
    assert "UNKNOWN" in markdown_path.read_text(encoding="utf-8")



def test_one_command_runner_preserves_bounded_universe_as_partial_report(tmp_path):
    from dataclasses import replace
    from v36_sec_biotech_scan import run_scan

    first = universe()
    second_issuer = replace(
        first.issuers[0],
        issuer_id="sec-cik-0000000002",
        legal_name="Second Example Therapeutics",
        listings=(Listing("EX2", "NASDAQ", "US", "USD", is_primary=True),),
    )
    bounded = AdapterBatch(
        first.source_name, first.market, first.retrieved_at, first.source_url,
        (first.issuers[0], second_issuer), first.warnings,
    )

    class ClinicalStub:
        def search_issuer(self, issuer, **_kwargs):
            return (), (), ()

    report, json_path, markdown_path = run_scan(
        bounded, Submissions(), Facts(), ClinicalStub(),
        "2026-12-17", tmp_path, max_issuers=1,
    )

    assert report["candidate_count"] == 1
    assert report["source_status"]["SEC"] == "PARTIAL"
    assert report["status"] == "PARTIAL_ANALYSIS"
    assert any("skipped by deterministic max_issuers bound" in warning
               for warning in report["warnings"])
    assert json_path.is_file() and markdown_path.is_file()
    assert "PARTIAL_ANALYSIS" in json_path.read_text(encoding="utf-8")
    assert "PARTIAL_ANALYSIS" in markdown_path.read_text(encoding="utf-8")


def test_skipped_primary_document_rows_propagate_partial_filing_coverage():
    result = run_sec_biotech_enrichment(
        universe(), Submissions(skipped_primary_documents=2), Facts(), "2026-12-17"
    )
    row = result.issuers[0]
    assert result.status == "PARTIAL"
    assert row.status == "PARTIAL"
    assert row.recent_filings is not None
    assert result.source_status["SEC_RECENT_FILINGS"] == "PARTIAL"
    assert any("2 unsafe SEC primary-document row(s) skipped" in w for w in row.warnings)


def test_stale_historical_burn_cannot_leak_into_pipeline_runway_or_report():
    from v36.sec_biotech_report import build_sec_biotech_report

    stale_facts = (
        xbrl_fact("CashAndCashEquivalentsAtCarryingValue", 12_000_000, None,
                  "2026-09-30", "2026-11-05"),
        xbrl_fact("NetCashProvidedByUsedInOperatingActivities", -3_000_000,
                  "2013-01-01", "2013-03-31", "2013-05-01"),
        xbrl_fact("NetCashProvidedByUsedInOperatingActivities", -3_600_000,
                  "2016-01-01", "2016-03-31", "2016-05-01"),
    )
    result = run_sec_biotech_enrichment(
        universe(), Submissions(), Facts(values=stale_facts), "2026-12-17"
    )
    report = build_sec_biotech_report(result, "2026-12-17")

    assert result.issuers[0].cash_runway.status == "UNKNOWN"
    assert result.issuers[0].cash_runway.runway_months is None
    assert report["candidates"][0]["cash_runway"]["status"] == "UNKNOWN"
    assert report["candidates"][0]["cash_runway"]["runway_months"] is None



def test_malformed_skipped_primary_document_count_marks_issuer_filing_coverage_partial():
    for invalid_count in (True, False, -1, "2", None):
        result = run_sec_biotech_enrichment(
            universe(), Submissions(skipped_primary_documents=invalid_count),
            Facts(), "2026-12-17",
        )
        row = result.issuers[0]
        assert result.status == "PARTIAL"
        assert row.status == "PARTIAL"
        assert result.source_status["SEC_RECENT_FILINGS"] == "PARTIAL"
        assert any(
            "invalid skipped-primary-document count" in warning
            for warning in row.warnings
        )


def test_missing_skipped_primary_document_count_keeps_filing_coverage_partial():
    class MissingCoverageSubmissions(Submissions):
        def fetch(self, cik):
            submission = super().fetch(cik)
            del submission.skipped_primary_documents
            return submission

    result = run_sec_biotech_enrichment(
        universe(), MissingCoverageSubmissions(), Facts(), "2026-12-20"
    )
    row = result.issuers[0]

    assert result.status == "PARTIAL"
    assert row.status == "PARTIAL"
    assert row.recent_filings is not None
    assert result.source_status["SEC_RECENT_FILINGS"] == "PARTIAL"
    assert any("invalid skipped-primary-document count" in warning for warning in row.warnings)



def test_financing_review_leads_are_bounded_to_same_recent_filings_window():
    class ManyFilingsSubmissions(Submissions):
        def fetch(self, cik):
            base = super().fetch(cik)
            filings = tuple(
                SimpleNamespace(
                    form="8-K" if index % 2 else "10-Q",
                    filing_date=f"2026-11-{30 - index:02d}",
                    accession_number=f"0000000001-26-{index:06d}",
                    primary_doc_url=f"https://www.sec.gov/Archives/edgar/data/1/000000000126{index:06d}/a.htm",
                )
                for index in range(30)
            )
            values = dict(base.__dict__)
            values["recent_filings"] = filings
            return SimpleNamespace(**values)

    result = run_sec_biotech_enrichment(
        universe(), ManyFilingsSubmissions(), Facts(), "2026-12-17"
    )
    row = result.issuers[0]

    assert len(row.recent_filings) == 20
    assert len(row.financing_review_leads) == 20
    assert row.financing_review_leads[0]["accession_number"] == row.recent_filings[0]["accession_number"]
    assert row.financing_review_leads[-1]["accession_number"] == row.recent_filings[-1]["accession_number"]


def test_one_command_runner_passes_validated_intelligence_cards_into_report(tmp_path):
    from v36.models import IntelligenceCard, Signal, EvidenceLevel, EvidenceRef
    from v36_sec_biotech_scan import run_scan

    class ClinicalStub:
        def search_issuer(self, issuer, **_kwargs):
            return (), (), ()

    card = IntelligenceCard(
        issuer_id="sec-cik-0000000001",
        ticker="EXM",
        as_of="2026-12-17",
        opportunity_score=71.0,
        risk_score=34.0,
        evidence_confidence=0.82,
        data_coverage=0.76,
        signals=(Signal(
            name="clinical_momentum",
            value=75.0,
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

    report, _, _ = run_scan(
        universe(), Submissions(), Facts(), ClinicalStub(),
        "2026-12-17", tmp_path,
        intelligence_cards={"sec-cik-0000000001": card},
    )

    candidate = report["candidates"][0]
    assert candidate["opportunity_score"] == 71.0
    assert candidate["risk_score"] == 34.0
    assert candidate["evidence_confidence"] == 0.82
    assert candidate["data_coverage"] == 0.76
    assert candidate["score_status"] == "VALIDATED_INTELLIGENCE_CARD"
    assert candidate["intelligence_card"]["signals"][0]["name"] == "clinical_momentum"


def test_pipeline_preserves_primary_filing_evidence_excerpts_in_report():
    from v36.sec_biotech_report import build_sec_biotech_report

    class DisclosingSubmissions(Submissions):
        def fetch_primary_document(self, filing):
            return (
                b"<html><p>Our investigational antibody product candidate is in "
                b"Phase II clinical development for treatment of disease.</p></html>"
            )

    result = run_sec_biotech_enrichment(
        universe(), DisclosingSubmissions(), Facts(), "2026-12-17"
    )
    report = build_sec_biotech_report(result, "2026-12-17")
    candidate = report["candidates"][0]

    pipeline_evidence = [
        item for item in candidate["evidence_details"]
        if item["evidence_type"] == "PIPELINE_DISCLOSURE"
    ]
    assert len(pipeline_evidence) == 1
    assert "investigational antibody" in pipeline_evidence[0]["detail"]
    assert pipeline_evidence[0]["observed_on"] == "2026-12-17"
    assert pipeline_evidence[0]["source_url"].startswith("https://www.sec.gov/Archives/")
    assert pipeline_evidence[0]["source_url"] in candidate["source_urls"]
    assert candidate["opportunity_score"] is None
    assert candidate["risk_score"] is None
