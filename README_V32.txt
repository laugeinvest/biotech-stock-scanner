# Biotech Daily Scanner V32.0

## Installation
1. Replace the repository root `daily_scan.py` with `daily_scan_v32.py`, renamed to `daily_scan.py`.
2. Replace `.github/workflows/daily_scan.yml` with `daily_scan_v32.yml`, renamed to `daily_scan.yml`.
3. Keep `app.py`, `requirements.txt`, and GitHub Secrets unchanged. The workflow installs `pypdf` for optional ASX PDF text extraction.
4. Run GitHub Actions manually once and inspect the CSV and run log.

## V32 changes
- Keeps separate US and international candidate pools from V31.
- For ASX candidates, visits the public ASX issuer announcements page (`/announcements.<code>`).
- Collects recent announcement headlines and relevant filing links.
- Downloads up to five recent quarterly cash-flow / financial / capital-related PDFs.
- Uses optional `pypdf` text extraction to attempt label-based Appendix 4C cash and operating cash-flow extraction.
- Reports local cash and runway in AUD fields, with source status and excerpt, when the PDF text is sufficiently clear.
- Does not mix AUD with USD or feed preliminary local extraction into the US SEC scoring model.
- Keeps all local filing numbers flagged for review against the original ASX announcement PDF.

## Important limitations
- ASX announcements pages and PDF link structures may change; retrieval is best-effort.
- PDF extraction can fail on scanned/image-only PDFs or complex table layouts.
- Appendix 4C is only required for certain categories of ASX entities; absence of an Appendix 4C is not evidence of no cash reporting.
- Extracted cash/burn is not audited; manually verify the original PDF and quarter-end date before using it.
- Warrant/option/placement mentions remain evidence leads, not a fully reconciled cap table.
- Non-ASX international candidates still require local exchange and filing adapters.
- No live ASX, Yahoo, SEC or GitHub Actions test was performed during generation.
