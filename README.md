# V35 Global Biotech Intelligence — isolated starter

This folder is an isolated V35 development starter. It does not modify or replace V34.

## Current verified baseline
The 4 Dec 2026 V34 Actions artifact contained 388 rows: 300 United States and 88 Australia ASX.
The reproducible 100-row audit used an 80/20 stratified sample. Its results are in
`baseline_test3_report.md`. This is a data-quality audit of the existing artifact,
not a fresh global scan and not a validation of clinical or financial truth.

## First engineering priorities
1. Global issuer master: canonical issuer ID, LEI/ISIN where available, primary listing,
   exchange, country, share class, ADR/secondary listing links.
2. Source adapters with explicit provenance and retrieval timestamps:
   SEC EDGAR, ASX announcements/Appendix 4C, EDINET, ESEF/OAM/national OAMs,
   SEDAR+, UK RNS/FCA, then additional exchanges.
3. Normalized financial facts preserving original value, currency, period, units,
   filing accession/document URL, and extraction method.
4. Clinical-trial matching with exact sponsor/organization matching and a review queue
   for ambiguous subsidiary or partner-sponsored studies.
5. Dilution ledger: warrants, ATM, converts, offerings, expiry, strike, capacity,
   drawn amount, source evidence; never infer fully diluted shares from keyword hits.
6. Evidence-aware scoring: missing data is UNKNOWN, not zero; confidence and coverage
   remain separate from opportunity score.
7. Regression tests against original filings before V35 can supersede V34.

## Run the baseline audit
```bash
python -m pip install pandas
python v35_test3_audit.py --input biotech_daily_scan_v34.csv --out results
```

## Release gates
- Do not claim global coverage until each market adapter has a verified issuer universe
  and a filing retrieval test.
- Do not publish cash runway unless cash and burn periods/currencies are comparable.
- Do not label dilution as cleared unless instruments are reconciled to source documents.
- Keep V34 production workflow unchanged until V35 passes the regression suite.

## V36 isolated engine (in progress)

V36 is developed in an isolated, provenance-aware Python package under `v36/`.
Implemented slices:
- typed evidence, signal and intelligence-card contracts;
- source-backed financial facts and conservative cash-runway calculation;
- runway safeguards for currency/unit mismatch, future cash-flow periods and duplicate periods;
- canonical issuer/listing registry supporting multiple markets per issuer, exactly one primary listing,
  and duplicate listing ownership protection;
- instrument-level dilution ledger that refuses a fully diluted share count when key evidence is missing;
- focused pytest coverage in `tests/test_v36_*.py` and an isolated GitHub Actions workflow.

The issuer registry is a foundation only: it does not yet ingest exchange universes or automatically
resolve mergers, ADRs, subsidiaries, or corporate actions. V36 is not a released global scanner.
The existing V34 production workflow is intentionally unchanged.

Run locally with:
```bash
python -m pip install pytest
python -m compileall -q v36 tests/test_v36_*.py
python -m pytest -q tests/test_v36_*.py
```

### V36 identity and adapter contracts

The issuer registry now supports name aliases as candidate matches (not automatic merges),
unique LEI ownership, depositary-receipt underlying references with explicit ratios, and
source-linked corporate-action relationships. Corporate actions are recorded as links;
they do not silently combine issuer histories.

A market-adapter contract now requires a source name, market scope, timezone-aware retrieval
timestamp, source URL, and a duplicate-free issuer batch. This is an interface and validation
layer only; it is not yet a live SEC/ASX/EDINET/DART connector.

### First live-market adapter: SEC EDGAR (development)

V36 now includes a read-only SEC issuer-universe adapter using the SEC's public
`company_tickers_exchange.json` association file, plus a CIK submissions-history reader
for filing metadata and primary-document URLs. Both clients require a declared
`SEC_USER_AGENT` value containing a monitored contact email and enforce a minimum
0.1-second interval between requests in each client instance.

Important limits:
- SEC ticker associations are discovery data, not a complete or guaranteed-current listing master.
- SEC ticker data does not establish an issuer's legal domicile. The adapter marks domicile
  as `ZZ` (unknown) until another verified source supplies it.
- The initial adapter does not classify biotech companies, calculate financials, or claim
  coverage of all US-listed issuers.
- Automated tests use mocked SEC responses; they do not represent a live SEC retrieval test.

Configure before a live test:
```bash
export SEC_USER_AGENT="Your Project Name contact@your-domain.example"
python -m pytest -q tests/test_v36_sec_*.py
```

### V36 SEC financial-data layer (development)

The SEC clients now share one process-wide request pacer (minimum 0.1 seconds between
requests) and retry transient HTTP 429/5xx/network failures with bounded backoff and
`Retry-After` support. A CIK companyfacts reader preserves taxonomy, concept, unit,
value, start/end dates, form, filed date, accession number, source URL and retrieval time.

The first metric map only returns candidate facts for selected US-GAAP cash and operating
cash-flow concepts. It does not yet convert year-to-date interim cash flows into quarters,
decide restricted-cash availability, or calculate runway. Those steps require period-aware
reconciliation and should not be inferred from a raw XBRL value.

SEC SIC codes 2833–2836 and 8731 are flagged as biotech/pharma research candidates only.
SIC is a broad historical industry classification, not a definitive biotech label; manual
review and other evidence are required. No company has been classified as a confirmed
biotech solely by SIC in this release.

Official SEC documentation: submissions and XBRL APIs are public JSON services; automated
clients must declare a User-Agent and keep total requests at or below 10 per second.


### SEC history completeness and transport regression (V36)

The submissions reader now preserves SEC older-history shard metadata (filename, filing
count and date span) from the issuer's submissions response. These are references only:
the shard JSON files are not downloaded or merged into the recent filing list yet.
Filing archive URL construction validates accession-number shape and restricts primary
document names to safe filename characters before creating an SEC archive URL.

The shared SEC transport has focused mocked regression tests for transient HTTP 429,
Retry-After handling, network retry/backoff, non-retryable HTTP errors and invalid retry
configuration. These tests validate client behavior, not live SEC service availability.


SEC regression checkpoint: accession and older-history filename validators were corrected after CI exposed over-escaped patterns. The next full V36 run is the release gate for this change.

The SEC submissions client can now fetch a validated older-history shard on demand and normalize its filing rows with provenance-preserving archive URLs. This remains a per-shard operation; callers must explicitly choose which history files to retrieve.


### SEC multi-period cash-flow normalization (V36)

A period-aware helper now derives discrete quarterly operating cash flow from compatible
SEC XBRL facts. It accepts a reported discrete quarter or subtracts a prior cumulative
fact with the same fiscal-period start, taxonomy, concept and unit (including Q4 as annual
less nine-month cumulative cash flow). It preserves source URLs, accession numbers and
the derivation method. Conflicting duplicate periods and mismatched fiscal starts/units
are omitted rather than guessed. This helper does not yet convert currencies, validate
issuer-specific accounting policy, or independently certify the underlying filing facts.

The SEC period layer also provides a trailing-twelve-month operating cash-flow summary,
but only when four non-overlapping consecutive quarters are present. It compares with
the prior TTM window only when eight consecutive quarters are available; direction is
based on the reported cash-flow amount (a less-negative value is labelled improving).
Missing or gapped periods do not receive a trend label.


### V36 normalized SEC financial history

The SEC financial layer now selects instant cash-balance facts separately from duration
cash-flow facts, with restricted-cash warnings. It also selects debt and share-count
candidates as instant facts only; these candidates are not summed automatically because
SEC tags can overlap or represent different share classes.

Quarterly capex is derived only from comparable duration facts. Free cash flow is calculated
as operating cash flow minus a positive reported capex outflow, and only when the exact
quarter and unit match. Missing or sign-ambiguous capex is not guessed. A TTM FCF trend
requires contiguous non-overlapping quarters and eight quarters for a prior-period comparison.
SEC-derived values remain unverified until the underlying filing and accounting treatment
are reviewed. This is a calculation layer, not a released company-level financial profile.


Financial selector safeguards were tightened: cash balances must be instant facts with a
currency unit; debt candidates must be instant currency facts; share-count candidates must
be instant facts measured in shares. The selector intentionally does not aggregate debt
components or infer total shares from similarly named monetary concepts.


A first issuer-level SEC financial-history assembler now combines the latest eligible cash
balance, quarterly operating cash flow, aligned free cash flow, TTM trend candidates, and
instant debt/share-count candidates into one CIK-scoped record. It rejects mixed-CIK inputs
and reports missing components as warnings. It does not publish a cash-runway estimate or
an investment score from these extracted facts; review and verification remain required.


The issuer-level profile now limits debt and share-count candidates to the latest available
reporting date. It keeps distinct debt tags separate (rather than summing potentially
overlapping concepts) and keeps only the latest filed observation for a repeated concept
and unit on that date. These remain review candidates, not a fully reconciled debt total or
verified capitalization figure.

FCF derivation also rejects non-currency units. Cash flow and capex must match on exact
quarter boundaries and currency unit; the selector does not perform FX conversion.


Financial profile quality checks now flag cash balances older than the latest available
operating cash-flow period and unsupported currency units. Identical duplicate quarterly
observations can be consolidated while retaining all accession references; conflicting
values for the same normalized quarter remain excluded as ambiguous.


### V36 dilution and runway safeguards (development)

The dilution ledger now supports stable instrument IDs, underlying security descriptions,
exercise-style and cashless-exercise evidence, registered capacity and drawn amount.
Duplicate instrument IDs block aggregation. Expired instruments are excluded only when a
caller supplies an explicit as-of date. Cashless exercise and unsupported instruments such
as convertible notes do not produce a simplistic one-for-one fully diluted share count.
Registered capacity and drawn amount are reported separately and are not added to current
shares outstanding.

A period-aware SEC runway estimate now requires a same-currency cash balance and a minimum
of four contiguous non-overlapping quarterly operating cash-flow observations ending no
later than the cash-balance date. Its output is explicitly labelled
`ESTIMATED_UNVERIFIED`; it is not a verified runway, forecast, or investment recommendation.
Missing or gapped quarters, unsupported currencies, and non-cash-generative periods receive
separate statuses rather than guessed month counts.


Registered and drawn capacity records also carry explicit units. Capacity totals are only
aggregated when every included record uses the same declared unit; mixed or missing units
remain separate and produce a warning. This prevents a dollar-denominated ATM capacity from
being added to a share-denominated equity-line capacity.


A first SEC financing-filing watchlist classifies registration statements, shelf filings,
prospectus supplements, current reports, quarterly/annual reports and proxy filings into
review leads. Form type alone is never treated as proof that an offering closed, a warrant
was issued, or dilution occurred. The next step is document-level extraction and
reconciliation against share-count and instrument disclosures.


Debt analysis now has a conservative reconciliation layer. It can sum same-date, same-currency
current and noncurrent components when exactly one supported pair is present. If a standalone
total tag overlaps those components, if both debt structures appear, or if currencies differ,
the profile refuses to calculate a total. A single reported total is retained as a candidate
with a warning about its definition and lease inclusion.


The issuer profile now reconciles a period-end common-share-count candidate separately
from weighted-average shares and other share classes. It preserves conflicting same-date,
same-concept filing values as ambiguous instead of silently choosing one. Different share
concepts are never added into a total. A single latest-filed common-share candidate remains
subject to cover-page date and class-scope review.


Runway estimates now prefer a complete, aligned four-quarter free-cash-flow series when
available. If that is not available, they fall back to operating cash flow and explicitly
state that capex is not reflected. Both paths remain unverified estimates and are not
forward projections; financing proceeds, debt maturities, restricted cash and future trial
spend still require separate review.


### V36 global data-normalization work
The isolated V36 branch now includes conservative payload normalizers for Japan EDINET filing metadata, Europe ESEF Inline XBRL facts, and ClinicalTrials.gov study records. These modules preserve source references and explicitly avoid treating filer/sponsor name similarity as confirmed identity. They are not yet full live crawlers or proof of complete international market coverage. See [V36 documentation](v36/README.md).


V36 also now includes typed cross-market issuer identifiers, a provider-neutral exchange-directory import contract, conservative cross-source universe assembly with conflict quarantine, and explicit source-coverage reporting. Japan EDINET, South Korea DART, Europe ESEF and ClinicalTrials.gov have payload-normalization foundations; full scheduled discovery and verified global completeness remain future work.


V36 now has an evidence-first issuer profile assembler and atomic identity ingestion. Japan EDINET and South Korea DART can be normalized, assigned typed legal-entity identifiers, and combined into a global snapshot without merging same-name companies across countries. See [V36 documentation](v36/README.md) for implemented scope and remaining live-validation requirements.


**Production safety:** V36 is developed on the isolated `v36-super-intelligence` branch. This development block has not changed the V34 production scanner or its morning schedule, and V36 is not connected to automated trading. Global API clients are read-only and require separately configured runtime credentials where applicable.


## V36 operational migration status (9 Dec 2026)

- The legacy V34 scheduled workflow is disabled in this migration branch; the historical V34 scanner source remains for audit/reference and is not the V36 engine.
- `v36_us_daily_scan.py` adds a read-only daily SEC issuer/ticker-universe intake snapshot using the V36 SEC EDGAR adapter.
- The intake report is deliberately not labelled a biotech-only shortlist: SEC ticker associations do not establish biotech classification, domicile, clinical status, runway, dilution or investment merit.
- The scheduled workflow targets 07:00 Europe/Copenhagen and uses a dual-UTC cron with a local-time daylight-saving guard.
- Before scheduled runs can operate, the repository Actions secret `SEC_USER_AGENT` must be configured with an identifying application name and a monitored contact email.
- GitHub scheduled workflows only run from the repository default branch. The V36 workflow must therefore be merged into `main` before the schedule is active.
- V36 remains under development; a successful SEC universe intake is not a release gate for the full global biotech intelligence scanner.
