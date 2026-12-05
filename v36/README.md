# V36 Global Biotech Intelligence Engine

V36 is developed on its own branch and does not replace V35 or the protected main/V34 line.

## Implemented modules
- **Sector classification:** separates direct product/pipeline evidence from indirect industry signals and adjacent medtech.
- **Clinical trial sponsor linking:** normalized legal names and explicitly supplied aliases create review-required candidates only. Ambiguous names, missing sponsors and invalid source records are not silently assigned.
- **Unified issuer profile:** combines sector classification, trial-link candidates, provenance-checked evidence and a transparent research-coverage gate.
- **Instrument-level dilution:** records warrants, options, convertibles and other instruments without treating missing conversion terms as zero. Fully diluted shares are reported only when all active instruments are quantified and identifiers are not duplicated; expired and settled instruments are handled separately.
- **Evidence discipline:** ticker/name-only matching, fuzzy sponsor attribution and unsupported source claims are excluded.

## Run the isolated V36 pipeline

V36 now has a reproducible universe-level orchestration layer and CLI. It accepts normalized, source-backed issuer and trial records; it does not yet discover every listed biotech issuer by itself.

```bash
python -m v36.scan --input universe.json --output v36_report.json --as-of 2026-12-04
python -m unittest discover -s v36/tests -v
```

The input JSON contains an `issuers` array. Each issuer has `issuer_id`, `legal_name`, optional `verified_aliases`, `sector_signals`, `evidence`, and optional `basic_shares` / `dilution_instruments`. A top-level `trials` array contains ClinicalTrials.gov sponsor records. Sponsor candidates are resolved across the complete issuer universe in one pass, so cross-issuer collisions remain ambiguous and unassigned.

## SEC financial fact extraction

The first SEC financial-document reader is implemented in `v36/sec_financials.py`.
It consumes an SEC Company Facts JSON payload and conservatively extracts cash
and operating cash flow only when both are standard-taxonomy USD facts from the
same filing accession, form, filing date and period end. It accepts quarter-like
(70–110 day) or annual-like (330–400 day) cash-flow durations and rejects
year-to-date durations rather than incorrectly treating them as one quarter.
The output is marked `EXTRACTED_REQUIRES_VALIDATION`; it is not yet a live
SEC downloader, complete financial-statement parser, or automatic cash-runway
input. SEC custom taxonomy extensions and non-USD facts are not yet normalized.

A read-only downloader is now available in `v36/sec_client.py`. It normalizes CIKs, sends a descriptive User-Agent, spaces requests, retries bounded 429/5xx/network failures, and exposes submissions and Company Facts JSON. It never submits filings. The live fetch is deliberately separate from extraction and does not silently mark facts as verified.\n\nThe SEC's public data.sec.gov submissions and XBRL APIs do not require API keys.
Requests must use a descriptive User-Agent and respect SEC fair-access limits.
See the [SEC EDGAR API documentation](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
and [SEC developer resources](https://www.sec.gov/about/developer-resources).

## SEC shares-outstanding extraction

The Inline XBRL reader now has a separate selector for the DEI `EntityCommonStockSharesOutstanding` fact. It requires a non-dimensional shares-unit instant fact, can verify the filing CIK, and rejects future or stale share-count dates. The result is explicitly labelled as basic shares outstanding, not fully diluted shares. It does not infer warrants, convertibles, ATM capacity, or post-filing issuances; those require a separate instrument-level filing audit.

## Filing-based financing language review

The SEC primary-document workflow now flags language associated with ATM/equity distribution agreements, registered offerings/private placements, warrants, convertible securities, equity facilities and stock splits. Each hit retains a source filing URL and excerpt and is explicitly labelled as a review candidate, not a verified instrument. The detector does not extract share quantities, exercise prices, conversion ratios, remaining capacity or legal status. Those terms must be reconciled against the actual filing exhibits and subsequent filings before any fully diluted share count is published.

## Research readiness
- `SCREENING_ONLY`: not classified as a biotech candidate.
- `INCOMPLETE_REQUIRES_RESEARCH`: biotech candidate, but evidence coverage or verification is insufficient.
- `RESEARCH_READY`: all five evidence categories (identity, sector, clinical, financial, dilution) are represented, at least half of supplied evidence items are marked verified, and no invalid evidence item was submitted. This is a research-data readiness flag, not an investment recommendation or proof of completeness.

## Validation
```bash
python -m unittest discover -s v36/tests -v
python -m pip install -r v35/requirements.txt
python -m unittest discover -s v35/tests -v
```

## Important limitations
Sponsor-name matching does not prove that a trial belongs to a listed parent company. Subsidiary relationships, licensing, co-development and asset ownership require separate documentary evidence. The V36 modules are not yet a production global scanner or a complete issuer universe.


## Live SEC validation sample

An opt-in live test and GitHub Actions workflow now fetch official Company Facts
for a small, fixed sample (Amgen, Gilead Sciences, Regeneron, Moderna and Vertex).
It checks CIK identity and payload integrity, then reports how many issuers yield
a same-filing standard-taxonomy USD cash/operating-cash-flow pair. Unsupported or
ambiguous facts are reported as coverage gaps; they are never converted to zero.
Run locally with `V36_LIVE_SEC=1 python -m unittest v36.tests.test_live_sec -v`.
The workflow is also manually runnable from GitHub Actions. Its sample is a
validation cohort, not a representative estimate of all listed biotech issuers.


## Live small-biotech SEC coverage cohort

A second opt-in live cohort covers SeaStar Medical (CIK 1831868), Black Diamond
Therapeutics (1701541), Candel Therapeutics (1841387) and Disc Medicine (1816736).
This deliberately stresses smaller issuers and a device-led company. The test
checks issuer CIK identity, official Company Facts availability, same-accession
and same-period pairing, and reports extraction coverage separately from gaps.
It does not assume that a missing supported standard fact means zero cash or zero
burn. Run with `V36_LIVE_SEC=1 python -m unittest v36.tests.test_live_small_biotech_sec -v`.
This four-company cohort is exploratory and not a market-wide coverage estimate.

The small-issuer live test also compares the extracted fact date with the latest
10-Q/10-K/20-F/40-F filing in SEC Submissions. A snapshot can therefore be
successfully parsed but still be labelled `STALE_SUPPORTED_FACTS` when a newer
periodic filing exists. This is intentional: successful parsing is not the same
as current coverage or a usable runway estimate.

The SEC client can now select the latest periodic filing from Submissions and
retrieve its primary filing document from the official Archives endpoint. The
small-biotech live cohort checks that these latest documents can be downloaded
and logs document size and Inline XBRL fact markers. This is a retrieval test;
full parsing of issuer-specific Inline XBRL contexts and custom taxonomy facts is
still under development and is not yet used to calculate runway.


## Inline XBRL primary-document reader

V36 now has a standard-library Inline XBRL reader in `v36/inline_xbrl.py`. It
extracts numeric/text fact values, concept QNames (including issuer custom
namespaces), context references, unit references, scale, sign, decimals and
basic context/unit metadata. The live small-biotech test runs it against each
latest SEC primary filing and reports parsed fact counts plus cash/operating
cash-flow concept candidates. This is intentionally a raw fact reader: it does
not yet resolve all continuation chains, transformation formats, dimensions,
complex units, or decide which issuer-specific concept is the authoritative
cash or operating cash-flow value. No runway is calculated from these raw facts.


## Warrant movement reconciliation

The new `v36/warrant_rollforward.py` module reconciles a single warrant series from a source-backed opening balance through newly issued, exercised, expired and cancelled warrants to a reported closing balance. It reports the variance and only marks a series reconciled when the opening and closing balances are present, movements have valid HTTPS source references, event IDs are unique, and the arithmetic matches. This is a calculation control, not automatic extraction or legal verification of warrant terms. It does not infer that exercised warrants resulted in issued common shares or cash proceeds; those require separate confirmation from the filing and transaction documents.


## Warrant balance tables and period comparisons

The SEC HTML warrant-table reader now detects two reporting periods from table headers when callers do not supply them, preserves section labels, ignores nested-table cell text, and checks whether reported section subtotals reconcile to the grand total in both periods. Its status remains `REPORTED_BALANCES_EXTRACTED_REQUIRES_FILING_VALIDATION`; a parsed table is not proof of a complete instrument register.

`v36/warrant_history.py` compares same-labelled rows across sequential filing periods and reports observed increases/decreases and unmatched labels. It deliberately does not attribute changes to exercises, new issuance, expirations, cancellations, splits or reclassifications. Those require event-level evidence from transaction documents and subsequent filings.


## Live warrant coverage and event candidates

The small-biotech live SEC cohort now attempts to locate two-period warrant balance tables for every sampled issuer, infers the period labels from each filing's own table headers, and compares same-labelled rows across the latest and preceding quarterly filings where available. SeaStar remains a required regression case with a filing-reported grand total assertion; other issuers report supported-table coverage gaps without treating missing tables as zero warrants.

`v36/warrant_events.py` flags narrative candidates for warrant exercises, issuance, expiration, cancellation and conversion. It records nearby quantities and source excerpts but never applies them to the warrant rollforward automatically. The live test prints these candidates for review only. Event-level rollforward still requires confirming the series, effective date, share quantity, split basis and transaction evidence in the primary exhibits/subsequent filings.


Warrant event candidates also carry a conservative language polarity label: `NEGATED`, `HYPOTHETICAL`, or `AFFIRMED_OR_UNCLEAR`. Nearby share quantities are recorded as text and remain unverified. These labels help prioritize review; they are not a substitute for reading the complete paragraph, exhibits and transaction documents, and they are never fed into the mathematical rollforward automatically.
