from dataclasses import replace

import pytest

from v36.sec_instrument_evidence import extract_sec_instrument_review_leads
from v36.sec_submissions import SecFiling


def filing():
    return SecFiling(
        cik="0001831868",
        accession_number="0001437749-26-036392",
        form="10-Q",
        filing_date="2026-11-12",
        primary_document="quarterly.htm",
        primary_doc_url=(
            "https://www.sec.gov/Archives/edgar/data/1831868/"
            "000143774926036392/quarterly.htm"
        ),
    )


def test_extracts_warrant_and_atm_body_review_leads_without_claiming_dilution():
    body = (
        b"<html><script>warrant and ATM offering</script>"
        b"<p>The company issued warrants to purchase up to 1,000,000 shares "
        b"at an exercise price of $2.50 per share.</p>"
        b"<p>The company also entered into an at-the-market sales agreement.</p></html>"
    )
    rows = extract_sec_instrument_review_leads(
        "sec-cik-0001831868", filing(), body, "2026-12-26"
    )
    assert {row.instrument_type for row in rows} == {"WARRANT", "ATM"}
    assert all(row.status == "REVIEW_ONLY_NOT_RECONCILED" for row in rows)
    assert all(row.source_url == filing().primary_doc_url for row in rows)
    assert all("shares" in row.excerpt.lower() or "market" in row.excerpt.lower() for row in rows)


def test_extracts_convertible_and_equity_facility_review_leads():
    body = (
        b"The issuer entered into convertible notes with an investor. "
        b"It also has a committed equity facility."
    )
    rows = extract_sec_instrument_review_leads(
        "sec-cik-0001831868", filing(), body, "2026-12-26"
    )
    assert {row.instrument_type for row in rows} == {"CONVERTIBLE", "EQUITY_FACILITY"}


def test_keyword_hits_never_become_instrument_evidence_in_hidden_html():
    body = (
        b"<html><script>warrants, convertible notes, at-the-market offering</script>"
        b"<p>Ordinary quarterly results.</p></html>"
    )
    assert extract_sec_instrument_review_leads(
        "sec-cik-0001831868", filing(), body, "2026-12-26"
    ) == ()


def test_future_filing_is_not_used():
    future = replace(filing(), filing_date="2026-12-27")
    assert extract_sec_instrument_review_leads(
        "sec-cik-0001831868", future, b"warrants", "2026-12-26"
    ) == ()


def test_rejects_mismatched_issuer_and_non_sec_source():
    with pytest.raises(ValueError, match="match the SEC filing CIK"):
        extract_sec_instrument_review_leads(
            "sec-cik-0000000001", filing(), b"warrants", "2026-12-26"
        )
    forged = replace(filing(), primary_doc_url="https://example.org/filing.htm")
    with pytest.raises(ValueError, match="official SEC primary filing URL"):
        extract_sec_instrument_review_leads(
            "sec-cik-0001831868", forged, b"warrants", "2026-12-26"
        )


def test_rejects_oversized_filing_body():
    from v36.sec_filing_evidence import MAX_FILING_BYTES
    with pytest.raises(ValueError, match="size limit"):
        extract_sec_instrument_review_leads(
            "sec-cik-0001831868", filing(), b"x" * (MAX_FILING_BYTES + 1), "2026-12-26"
        )
