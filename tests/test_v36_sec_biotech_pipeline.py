from datetime import datetime, timezone
from types import SimpleNamespace

from v36.adapters import AdapterBatch
from v36.issuers import Issuer, Listing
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


class Submissions:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = 0

    def fetch(self, cik):
        self.calls += 1
        if self.fail:
            raise OSError("offline")
        filing = SimpleNamespace(
            form="10-Q", filing_date="2026-11-10",
            accession_number="0000000001-26-000001",
            primary_doc_url="https://www.sec.gov/Archives/edgar/data/1/000000000126000001/a.htm",
        )
        return SimpleNamespace(
            cik=cik, sic="2836", sic_description="Biological Products",
            source_url=f"https://data.sec.gov/submissions/CIK{cik}.json",
            recent_filings=(filing,),
        )


class Facts:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def fetch(self, cik):
        self.calls.append(cik)
        if self.fail:
            raise TimeoutError("facts timeout")
        return (SimpleNamespace(value=1), SimpleNamespace(value=2))


def test_pipeline_enriches_sic_review_lead_with_sec_facts_and_recent_filings():
    submissions, facts = Submissions(), Facts()
    result = run_sec_biotech_enrichment(
        universe(), submissions, facts, "2026-12-17"
    )
    assert result.status == "SUCCESS"
    assert result.universe_count == 1
    assert result.enriched_count == 1
    row = result.issuers[0]
    assert row.triage_status == "REVIEW"
    assert row.companyfacts_count == 2
    assert row.companyfacts_url == "https://data.sec.gov/api/xbrl/companyfacts/CIK0000000001.json"
    assert row.recent_filings[0]["form"] == "10-Q"
    assert row.recent_filings[0]["url"].startswith("https://www.sec.gov/")
    assert facts.calls == ["0000000001"]
    # One submissions call for discovery and one for filing detail.
    assert submissions.calls == 2


def test_partial_companyfacts_failure_does_not_invent_zero_values():
    result = run_sec_biotech_enrichment(
        universe(), Submissions(), Facts(fail=True), "2026-12-17"
    )
    assert result.status == "PARTIAL"
    row = result.issuers[0]
    assert row.companyfacts_count is None
    assert row.companyfacts_url is None
    assert row.recent_filings is not None
    assert row.status == "PARTIAL"
    assert "companyfacts unavailable" in row.warnings[0]


def test_empty_universe_is_not_reported_as_successful_scan():
    empty = AdapterBatch(
        "SEC EDGAR company_tickers_exchange", "US",
        datetime(2026, 12, 17, tzinfo=timezone.utc),
        "https://www.sec.gov/files/company_tickers_exchange.json", (),
    )
    result = run_sec_biotech_enrichment(empty, Submissions(), Facts(), "2026-12-17")
    assert result.status == "NO_REVIEW_LEADS"
    assert result.enriched_count == 0
    assert result.source_status["SEC_COMPANYFACTS"] == "NOT_ATTEMPTED"
