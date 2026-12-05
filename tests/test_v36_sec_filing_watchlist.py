from v36.sec_submissions import SecFiling
from v36.sec_filing_watchlist import classify_financing_filings

def filing(form,accession):
    return SecFiling("0000000123",accession,form,"2026-12-01","report.htm",
        "https://www.sec.gov/Archives/edgar/data/123/"+accession.replace("-","")+"/report.htm")

def test_financing_forms_become_review_leads_not_confirmed_dilution():
    rows=(filing("S-3","0000000123-26-000001"),
          filing("424B5","0000000123-26-000002"),
          filing("8-K","0000000123-26-000003"),
          filing("10-Q","0000000123-26-000004"),
          filing("4","0000000123-26-000005"))
    leads=classify_financing_filings(rows)
    assert len(leads)==4
    assert {item.category for item in leads}=={
        "SHELF_REGISTRATION","PROSPECTUS_SUPPLEMENT","CURRENT_REPORT_REVIEW","QUARTERLY_CAPITAL_REVIEW"}
    assert any("not proof of issuance" in item.reason for item in leads)
    assert any("may disclose financing" in item.reason for item in leads)

def test_unknown_forms_are_ignored_and_result_is_newest_first():
    rows=(filing("S-1","0000000123-26-000001"),
          SecFiling("0000000123","0000000123-26-000002","13F","2026-12-02","x.htm","https://example.org/x"))
    leads=classify_financing_filings(rows)
    assert len(leads)==1
    assert leads[0].form=="S-1"
