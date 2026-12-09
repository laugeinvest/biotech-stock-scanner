"""SEC filing-form watchlist for financing and dilution review.

A form classification is only a document-review lead. It never asserts that capital was
raised, warrants were issued, or dilution occurred.
"""
from __future__ import annotations
from dataclasses import dataclass
from .sec_submissions import SecFiling

@dataclass(frozen=True)
class FilingReviewLead:
    accession_number: str
    form: str
    filing_date: str
    category: str
    priority: str
    reason: str
    source_url: str

_FORM_RULES={
    "S-1":("REGISTRATION_STATEMENT","HIGH","May register securities for a public offering or resale; inspect exhibits and prospectus."),
    "S-3":("SHELF_REGISTRATION","HIGH","May register shelf capacity; registration alone is not proof of issuance."),
    "F-1":("FOREIGN_ISSUER_REGISTRATION","HIGH","May register securities for an offering; inspect prospectus and exhibits."),
    "F-3":("FOREIGN_ISSUER_SHELF","HIGH","May register shelf capacity; registration alone is not proof of issuance."),
    "424B1":("PROSPECTUS","HIGH","Prospectus filing; inspect offering terms and securities covered."),
    "424B2":("PROSPECTUS","HIGH","Prospectus filing; inspect offering terms and securities covered."),
    "424B3":("PROSPECTUS","HIGH","Prospectus filing; inspect offering terms and securities covered."),
    "424B4":("PROSPECTUS","HIGH","Final prospectus; inspect offering size, price and securities."),
    "424B5":("PROSPECTUS_SUPPLEMENT","HIGH","Prospectus supplement; inspect whether a takedown or other transaction occurred."),
    "8-K":("CURRENT_REPORT_REVIEW","MEDIUM","Current report may disclose financing, warrant, conversion or share-count events."),
    "10-Q":("QUARTERLY_CAPITAL_REVIEW","MEDIUM","Review liquidity, equity issuance, warrants, converts and share-count disclosures."),
    "10-K":("ANNUAL_CAPITAL_REVIEW","MEDIUM","Review annual liquidity, equity issuance, warrants, converts and share-count disclosures."),
    "20-F":("FOREIGN_ANNUAL_CAPITAL_REVIEW","MEDIUM","Review foreign issuer annual financial and capital disclosures."),
    "6-K":("FOREIGN_CURRENT_REPORT_REVIEW","MEDIUM","Foreign issuer report may disclose financing or capital events."),
    "DEF 14A":("PROXY_CAPITAL_REVIEW","MEDIUM","Proxy may contain equity-plan, authorization or compensation-share proposals."),
}

def classify_financing_filings(filings: tuple[SecFiling,...]) -> tuple[FilingReviewLead,...]:
    leads=[]
    for filing in filings:
        form=filing.form.strip().upper()
        rule=_FORM_RULES.get(form)
        if rule is None:
            continue
        category,priority,reason=rule
        leads.append(FilingReviewLead(filing.accession_number,form,filing.filing_date,
            category,priority,reason,filing.primary_doc_url))
    return tuple(sorted(leads,key=lambda x:(x.filing_date,x.priority,x.form),reverse=True))
