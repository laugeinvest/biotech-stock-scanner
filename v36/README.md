# V36 — Biotech Super Intelligence

V36 is a new, isolated intelligence and evaluation layer developed alongside V35. It does not replace V35 and is not connected to live trading.

## First implementation slice
- Typed intelligence cards and evidence-linked signals.
- Transparent weighted baseline score with explicit coverage and confidence gates.
- Separate risk score; incomplete risk data is explicitly warned about.
- Forecast snapshots with methodology version and horizon.
- Outcome resolution only after the forecast horizon has elapsed.
- Brier score, directional accuracy and maximum drawdown evaluation utilities.
- SQLite persistence for cards, signals, forecasts and outcomes.

## Critical limitations and current integration boundary
- The baseline formula is a transparent heuristic, not a trained AI model or validated return predictor.
- Forecast probabilities are not calibrated until evaluated on a sufficiently large point-in-time dataset.
- Outcome prices must be adjusted consistently for splits and distributions upstream.
- V36 now includes official-source payload normalizers, a read-only SEC companyfacts client, a read-only ClinicalTrials.gov API v2 client, source scheduling contracts, global-universe assembly, evidence reconciliation and SQLite persistence.
- EDINET, ESEF and DART modules currently normalize official-source payloads; their complete scheduled crawlers, authentication setup and verified exchange-universe coverage are not complete.
- The global source registry is an execution framework, not proof that every market has a working adapter. Market coverage must be measured from successful source runs and defensible denominators.
- Live market-price ingestion, corporate-action-adjusted price histories, complete catalyst extraction and calibrated prediction models remain separate unfinished workstreams.
- No automated orders or investment decisions are made.

## Run tests
From repository root: python -m unittest discover -s v36/tests -v


## Scoring and evaluation safeguards
- Duplicate signal dimensions are rejected rather than silently overwritten.
- Signal values must be finite and within 0–100; unknown-direction signals do not count toward coverage.
- Weight and confidence/coverage thresholds are validated before scoring.
- Forecast evaluation refuses mismatched input lengths and non-finite probabilities/returns.
- Directional accuracy excludes NEUTRAL predictions from its denominator; this is reported as a metric limitation, not treated as a correct call.
- These safeguards improve data integrity but do not validate predictive performance or calibrate probabilities.


## Japan EDINET discovery slice
- `v36.edinet` normalizes already-retrieved official EDINET API v2 document-list metadata into provenance-linked filing leads.
- Stable filer identity prefers a validated Japanese corporate number (JCN), with EDINET code as a fallback; conflicting names or code ownership are excluded rather than silently merged.
- EDINET filers are not assumed to be listed or biotech. Exchange/security matching and biotech classification remain separate verification steps.
- This is a payload normalizer, not a scheduled API crawler or an automatic EDINET API-key setup.


## Europe ESEF and Japan EDINET normalization
- `v36.esef` accepts facts already parsed from official ESEF XHTML and preserves numeric values, context/unit references, scale, decimals, hidden status, source URL and retrieval time.
- It does not infer IFRS meaning from issuer-specific extension concepts; semantic mapping and OAM document discovery are separate tasks.
- `v36.edinet` normalizes EDINET filing-list metadata into Japanese issuer discovery leads without assuming every filer is listed or biotech.
- Both modules are deterministic payload normalizers; scheduled source crawling, authentication and complete market-universe coverage are not yet implemented.


## ClinicalTrials.gov study normalization
- `v36.clinical_trials` normalizes NCT identifiers, titles, sponsor names, phases, statuses, dates, conditions, interventions and canonical study URLs.
- Sponsor matching emits `EXACT_NAME_REVIEW`, `STRONG_OVERLAP_REVIEW` or `FUZZY_REVIEW`; no name-only match is considered verified sponsorship.
- Subsidiaries, CROs, academic partners and co-sponsors still require documentary verification before trial attribution.


## South Korea DART discovery slice
- `v36.dart` normalizes parsed DART Open API corporation-list rows into Korean issuer candidates.
- DART corporation codes are retained as source identifiers; six-digit stock codes are discovery metadata only and are not assigned an exchange without verification.
- Conflicting corporation names for one DART code are excluded from the batch. Listed status and biotech classification remain separate checks.


## Global identity and listing-directory foundation
- `v36.issuer_identifiers` stores typed LEI, SEC CIK, EDINET, Japanese corporate number, DART and other identifiers with source provenance and unique ownership checks.
- SEC CIKs are canonicalized to ten digits; identifiers cannot silently be assigned to two issuer records.
- `v36.listing_directory` provides a provider-neutral contract for official exchange directory imports. It requires a source-stable issuer key, exactly one primary listing and explicit HTTPS source provenance.
- Listing venue/country is not treated as legal domicile; unknown domicile remains `ZZ` until separately verified.


## Global coverage reporting
- `v36.coverage` records per-source and per-market run status, accepted/rejected counts, retrieval timestamp and optional known universe denominator.
- Coverage remains unknown when no defensible denominator exists. Percentages from overlapping sources are not averaged into a misleading market-wide figure.
- Market summaries reject cross-market source mixing; source failures and unconfigured sources remain visible rather than disappearing from the scorecard.


Coverage snapshots are also persisted in SQLite alongside intelligence cards, signals, forecasts and outcomes. This makes source freshness and failed/partial ingestion visible in the same historical record rather than only in transient logs.


## Cross-source global universe assembly
- `v36.universe` combines validated adapter batches into a snapshot with source coverage.
- Identical records are deduplicated only by exact stable issuer ID and exact record equality.
- Conflicting records under one identifier are quarantined for review; different identifiers with similar names are never automatically merged.
- Source warnings propagate into PARTIAL coverage, and the total universe size remains explicitly unknown until a defensible denominator is available.


## Biotech-universe candidate triage
- `v36.biotech_candidates` combines verified industry, company-description, pipeline, clinical-trial and regulatory-product evidence into review priority.
- Two distinct verified evidence categories from at least two independent source URLs raise review priority; they do not produce a definitive biotech label.
- Unverified sponsor/name matches cannot be counted as verified clinical evidence. No evidence remains UNKNOWN rather than being scored as negative.


## Evidence freshness
- `v36.freshness` classifies evidence as FRESH, STALE, UNKNOWN or FUTURE_DATED using an explicit source-specific age limit.
- Missing dates remain UNKNOWN; future-dated records are not treated as fresh.
- The freshness window must be selected by the consuming evidence type; there is no universal expiry period for all clinical, regulatory and financial facts.


EDINET and DART now also have read-only API clients that accept runtime API keys, apply basic request/response safeguards, and return the shared `AdapterBatch` contract. The keys must be obtained by the user from the official services and supplied through runtime secrets; none are stored in the repository. Live credentials and real-world end-to-end access have not yet been validated.


ClinicalTrials.gov now also has a bounded, read-only API v2 sponsor-search client. It follows pagination with a configurable page cap, rejects repeated page tokens and oversized responses, and returns normalized study leads. Sponsor-search results are not a complete global clinical-trial universe and still require issuer attribution review.


The provider-neutral listing-directory contract now includes a UTF-8 CSV parser with explicit per-provider column mappings. This allows official exchange files to be ingested without hardcoding one exchange's changing column names; a source-stable issuer key and exactly one primary listing remain mandatory for issuer creation.


## Atomic identity ingestion
- `v36.identity_ingest` links adapter batches to typed issuer identifiers only when every identifier belongs to an issuer in that batch.
- Identifier batches are committed atomically; one ownership conflict leaves the global identifier registry unchanged.
- Missing identifiers are reported rather than inferred from company names or ticker similarity.


## Unified issuer intelligence profile
- `v36.issuer_profile` assembles biotech triage, clinical-trial sponsor review, cash runway, debt, share count, dilution and source coverage into one issuer-level record.
- Trial links are included only when a study record and a sponsor-match review both exist for the same NCT ID and issuer.
- Conflicting study or sponsor records are quarantined. Failed sources and unavailable financial metrics remain explicit warnings rather than being replaced with zero values.


## Global source operations
- `v36.source_registry` declares each source, market, cadence, enabled state and optional environment-variable name for credentials. Secret values are never stored in the registry.
- `v36.source_runner` executes adapters with fault isolation: one unavailable market does not stop the remaining sources.
- `v36.source_scheduler` selects sources whose configured cadence has elapsed and can reload last actual attempts from SQLite.
- `v36.source_health` reports HEALTHY, STALE, FAILED, UNKNOWN or NOT_CONFIGURED from persisted attempts. Freshness is compared to each source's configured cadence, not a universal hardcoded interval.


## Global discovery orchestration
- `v36.global_sources` declares a default inventory covering SEC EDGAR, ASX, SEDAR+, UK FCA/issuer announcements, ESEF, EDINET, DART, HKEX and ClinicalTrials.gov.
- The inventory is intentionally explicit: a source is enabled only when a tested adapter factory is injected. Listing a source does not mean its connector is complete.
- `v36.global_discovery` runs only due sources, isolates failures, assembles the accepted issuer universe and persists every source coverage result.
- `v36.source_health` can report the freshness and operational status of each configured source from persisted history.
- No global completeness percentage is emitted without a defensible universe denominator. No V36 scheduled production job is enabled yet.


## Shared XBRL parser and ESEF financial candidates
- `v36.xbrl_parser` parses bounded XML documents containing Inline XBRL or traditional XBRL instance facts, preserving taxonomy namespace, context, unit, raw numeric value, sign, scale, source URL and retrieval time.
- DTD/entity declarations and oversized documents are rejected. Numeric sign and scale remain separate so downstream normalization applies them exactly once.
- `v36.esef_metrics` maps only a narrow standard IFRS allow-list. Dimensioned contexts are excluded until dimensional consolidation is explicitly reconciled.
- `v36.esef_resolution` refuses conflicting latest values, mixed units and ambiguous periods instead of selecting one silently.
- `v36.esef_financials` converts reconciled ESEF values into common `FinancialFact` records with `verified=False`. Extraction is not accounting verification.

## EDINET and DART document workflows
- EDINET can download XBRL/XML ZIP members and pass them through the shared parser; document paths, archive size, member count and CRC are checked before parsing.
- DART now has bounded filing-list pagination by corporation code and receipt-number-based archive download. Filing leads retain receipt IDs and official source URLs.
- Both regulator clients remain read-only. API credentials are supplied at runtime and are not stored in GitHub source files.

## Clinical-trial issuer discovery safeguards
- ClinicalTrials.gov searches can be scoped to an issuer legal name and declared aliases, with a configurable query cap and bounded pagination.
- Identical NCT records are deduplicated; conflicting records for one NCT ID are quarantined.
- Sponsor matching can consider declared aliases but remains a review lead, never proof of a subsidiary or legal sponsor relationship.
- Issuer profiles now omit explicit `NO_MATCH` and `UNKNOWN` sponsor results and add a manual verification warning to every attached clinical-trial link.


## Persistent issuer profile snapshots
- `v36.store.V36Store.save_issuer_profile` stores the complete unified issuer profile as deterministic JSON, including nested clinical links, financial candidates, source coverage and warnings.
- Snapshots are content-addressed by issuer, as-of date and canonical payload; saving an identical snapshot is idempotent.
- `issuer_profile_rows` supports retrieval by issuer ID and preserves Decimal/date/enum values as explicit JSON strings/values.
- This is a persistence layer only: live source orchestration and profile construction still need to be wired into the scheduled scanner before daily global profiles are produced.


## Persistent global issuer registry observations
- Global discovery now persists each accepted issuer snapshot with the official adapter batch source name and URL.
- Explicit LEI and listing ISIN values are stored as source-backed identifier observations with observation time and source provenance.
- Identifier observations are deliberately marked unverified: syntactic presence in an issuer record is not equivalent to independent verification or ownership confirmation.
- Repeated identical observations are idempotent. Conflicting identity ownership is not auto-merged.
- This remains a development persistence layer; only configured adapters with real, tested source access contribute records.


## Cross-market currency conversion safeguards
- `v36.currencies` provides one shared ISO 4217 currency-code allow-list for financial facts and listing records.
- `v36.fx` converts a financial fact only when an explicitly supplied FX rate has the exact same effective date as the fact's period end and the currency-pair direction matches.
- Missing, stale-date, reversed-pair or unverified FX evidence produces no converted value.
- A conversion retains the original source fact and FX evidence separately. A converted value is explicitly `CONVERTED_UNVERIFIED`; it is not accounting verification and does not replace the original currency amount.
- No live FX feed is configured by this module; rates must come from a separately validated source adapter.


## FX integration in unified issuer profiles
- `v36.issuer_profile` can now accept source financial facts, dated FX observations and an explicit reporting currency.
- The profile stores a separate conversion result for each source fact; it never replaces the original currency amount or source provenance.
- Duplicate rates for the same currency pair and period-end date are quarantined as `AMBIGUOUS_RATE`.
- Missing rates, unverified rates and mismatched dates remain visible in profile warnings; no synthetic zero or guessed conversion is created.
- Converted values remain explicitly unverified and are not yet used to calculate runway, debt or valuation metrics. Those downstream metrics require their own period, scope and accounting reconciliation.


## Free ECB FX reference-rate source
- `v36.ecb_fx` parses the European Central Bank's published historical euro reference-rate XML for EUR/USD, EUR/JPY, EUR/KRW and other reported currencies.
- The parser is deterministic and consumes downloaded XML; it does not make network requests or require a paid API.
- Each observation retains its exact effective date, retrieval date and official ECB source URL.
- ECB observations are deliberately marked unverified by this ingestion layer. They are not automatically used to emit converted accounting values until a separate validation policy approves them.
- No cross-rate triangulation or nearest-date substitution is performed.


## ECB ingestion safety
- The ECB XML normalizer enforces a 20 MB input limit and rejects DTD/entity declarations before parsing.
- Malformed XML is rejected; malformed individual rate observations are omitted rather than guessed.
- This parser is a normalization component only. A scheduled fetcher, source-integrity checks and explicit rate-verification policy remain separate work.


## ECB reference-rate fetcher
- `fetch_ecb_reference_rates` downloads the public ECB historical XML over a fixed HTTPS endpoint; no key or paid service is required.
- The response is read with a strict size ceiling and parsed with the same XML safety checks as locally supplied payloads.
- Timeout, retrieval date and response parsing are explicit; tests inject a fake opener so CI never depends on external network access.
- Fetching is now available as a callable component, but it is not yet scheduled or wired into the daily production scanner.


## Persistent FX evidence store
- SQLite now stores dated FX observations with pair, exact decimal rate, effective/retrieval dates, source name/URL and verification flag.
- Observations from different sources or with different values are retained separately; the store never overwrites a conflicting rate with the latest arrival.
- Re-inserting the exact same observation is idempotent.
- The batch conversion layer remains responsible for quarantining ambiguous same-day rates.


## Persistent issuer financial-fact ledger
- Issuer-linked accounting facts can be stored independently of derived profiles, keyed by issuer and concept with exact decimal value, currency, period end, unit, source name/URL, retrieval date and verification flag.
- Identical observations are idempotent; different source observations remain separately traceable.
- Typed facts can be reloaded for downstream runway, debt and cross-currency analysis without changing their original values or verification state.

### Financial-fact ledger regression coverage
- Store tests verify that identical observations are idempotent while different source observations for the same issuer, concept and period are retained side by side.
- Tests also verify issuer and concept filtering and preservation of each observation's source, value and verification flag.
- A conflicting observation is not automatically selected as the correct accounting value; reconciliation remains a separate evidence and accounting-policy step.

### Financial runway and cross-market resolution tests
- Runway regression tests cover missing and unverified inputs, currency/unit mismatches, future-dated cash-flow periods, duplicate periods, cash-generative flows and the average-burn calculation.
- ESEF resolution tests ensure conflicting latest values, mixed units and different period contexts remain unresolved; matching candidates remain explicitly candidates, not verified accounting facts.
- SEC instant-fact tests confirm that duration facts are excluded from balance metrics, latest reporting dates are selected, and share-count facts require share units.

### Cross-source financial fact reconciliation
- `v36.financial_reconciliation` compares source observations only after issuer and canonical concept have been explicitly linked.
- Different reporting dates and different currencies/units remain separate or incomparable; they are never averaged or implicitly converted.
- Financial observations are labeled `CORROBORATED` only when adapters explicitly attach distinct, provenance-supported `independence_group` values. Different URLs, hostnames or display labels alone do not prove independent evidence. Conflicting values return no selected value and retain all source references.
- The resolver does not infer that two taxonomy concepts are equivalent, nor does it decide consolidated scope or accounting correctness.

### Issuer-profile integration for cross-source financial reconciliation
- Issuer profiles can retain the complete financial reconciliation result for each canonical concept.
- A reconciliation result for a different issuer is rejected.
- Conflicting values, incomparable units/currencies, missing observations and multiple periods are surfaced as profile warnings; no conflicting value is substituted into runway or valuation calculations.
### Regulator adapter contract and EDINET metadata mapping
- The SEC registry display name now exactly matches the concrete SEC adapter's source_name, preventing the shared runner from rejecting an otherwise valid SEC batch on a string-contract mismatch.
- EDINET document-list normalization reads the official periodStart and periodEnd JSON fields first. Legacy localized aliases remain fallback-only for older fixtures.
- Regression tests cover the SEC registry/runner contract and EDINET period metadata mapping.
### Evidence and XML boundary hardening
- FinancialFact now rejects non-Decimal values, non-date period/retrieval metadata, empty units and non-boolean verification flags before facts enter downstream calculations.
- The generic XBRL parser enforces payload type and byte limits before namespace iteration, and detects DTD/entity declarations even in UTF-16 encoded XML.
- Regression tests cover invalid trust metadata, XML size bounds and encoded entity declarations.
### Bounded ClinicalTrials.gov issuer enrichment
- The new clinical enrichment stage searches issuer legal names and declared aliases with explicit per-issuer query/page limits.
- Sponsor-name similarity produces review-only links; it does not assert legal sponsorship, subsidiary ownership or trial ownership.
- API failures are isolated per issuer, unprocessed issuers are marked NOT_RUN, and conflicting records for the same NCT identifier are quarantined across the batch.
### Global discovery to persisted clinical enrichment
- Global discovery now accepts an optional read-only ClinicalTrials.gov client and enriches the exact, conflict-screened issuer universe produced by regulator/listing adapters.
- Clinical enrichment results are persisted as deterministic, immutable daily snapshots in SQLite, with a retrieval method for downstream issuer-profile assembly.
- The clinical stage is opt-in: existing global discovery runs retain their previous behavior when no clinical client is supplied. Optional issuer caps make API workload explicit; skipped issuers remain visible as NOT_RUN.


## Issuer profile date integrity
- Unified issuer profiles require a canonical ISO calendar date (YYYY-MM-DD) for their as-of timestamp.
- Datetimes, impossible calendar dates and loosely formatted dates are rejected before a profile can be persisted or compared, preventing ambiguous snapshot ordering.



## Unified issuer-profile assembly from persisted evidence
- `v36.issuer_profile.build_issuer_profile_from_store` rehydrates persisted financial facts and dated FX observations, reconciles each canonical concept, and can attach clinical-trial leads from a typed enrichment snapshot.
- `build_issuer_profiles_from_store` creates a deterministic, deduplicated batch of profiles for discovered issuer IDs.
- Missing biotech evidence produces an explicit `UNKNOWN` triage assessment, not a negative classification.
- Sponsor-name trial attribution remains review-only; only studies with a sponsor-match lead for the requested issuer are attached.
- Reporting currency must be supplied when persisted financial facts or FX observations are to be converted. Original facts, currency, period and provenance remain available.
- These builders assemble already-ingested evidence; they do not themselves discover filings, verify corporate ownership, or create missing financial/clinical facts.



The global profile batch builder can also persist a complete set of assembled profiles from a `GlobalUniverseSnapshot`. It assembles all profiles before saving them, deduplicates issuer IDs deterministically, and retains `UNKNOWN` when biotech evidence has not yet been ingested. It is a post-discovery assembly step, not an automatic classification source.



Persisted ClinicalTrials.gov enrichment can be rehydrated by its deterministic run ID with `V36Store.load_clinical_enrichment`; the profile builder accepts that run ID directly. Financial observations are reconciled separately by canonical concept and reporting period, so consecutive annual reports are not incorrectly treated as conflicting periods.



## Profile-batch input integrity
- Batch builders validate the canonical as-of date even when the requested issuer set is empty.
- Issuer IDs must be supplied as an iterable of non-empty strings; a scalar string is rejected rather than split into characters.
- Optional per-issuer assessment, reporting-currency and source-coverage inputs must be mappings keyed by stable issuer ID.
- Typed biotech assessments and source-coverage records are checked before a profile is emitted. Missing biotech evidence remains UNKNOWN.
- Global universe profile persistence validates every issuer identity before assembling or storing the batch.



## Optional end-to-end profile generation during discovery
- `run_global_discovery(..., build_profiles=True)` can now assemble and persist one unified issuer profile for each accepted issuer after source discovery and optional clinical enrichment.
- When a clinical enrichment run is performed, profiles reload that exact persisted run ID rather than relying on transient in-memory results.
- Profile generation remains opt-in to preserve existing discovery behavior and to make its additional SQLite work explicit.
- The result reports `issuer_profiles_saved`; this count is not a claim that every issuer is biotech or that all evidence categories are populated.



## Additional input and orchestration safeguards
- Profile batches reject duplicate issuer IDs and evidence mappings keyed to issuers outside the requested batch.
- Clinical enrichment accepts only typed issuer records and validates each adapter response before using it. A malformed response is isolated to that issuer and recorded as FAILED coverage rather than contaminating other issuer results.
- Global discovery requires a timezone-aware execution timestamp and a typed source registry before scheduling work.



## Atomic issuer discovery persistence
- Accepted issuer snapshots and their source-observed LEI/ISIN identifiers can be written through one SQLite transaction.
- The full batch is serialized and validated before the transaction begins; malformed provenance or duplicate issuer IDs leave both tables unchanged.
- Snapshot and identifier counters report newly inserted rows, not attempted rows, so idempotent reruns do not inflate persisted-record metrics.
- Existing stores without the batch method retain the compatibility fallback in global discovery.
- Atomic discovery persistence accepts only typed `Issuer` records and HTTPS provenance; malformed record shapes are rejected before any database write.
- Unified issuer profile construction now checks that every evidence collection and optional financial summary is the expected typed record before reconciliation or linking begins.
- The financial reconciliation layer counts only explicit independence groups supplied by trusted source adapters; callers must not invent groups merely to increase corroboration scores.
- Persisted ClinicalTrials.gov enrichment snapshots are schema-checked before rehydration. Invalid run IDs, malformed JSON, missing collections and malformed record entries fail explicitly instead of producing partially typed evidence.
- Clinical study and sponsor-match records enforce NCT identity, source URL, timezone-aware retrieval, typed list fields, bounded similarity and an explicit review status at construction time.
- Profile generation from a global universe requires canonical `Issuer` model instances, not arbitrary objects that merely expose an `issuer_id` attribute.
- Financial fact ingestion supports an atomic batch API for canonical concept/fact pairs. It validates the complete batch before writing, rejects duplicate observations inside a batch, and reports only newly inserted rows on idempotent reruns.
- Dated FX evidence has the same atomic batch-ingestion contract: typed rates are validated as a complete batch, duplicate rows are rejected, and reruns report only newly inserted observations.
- Profile assembly now queries FX storage only for the issuer's required source-currency/reporting-currency pairs and exact financial period-end dates. It no longer loads the entire global FX table for each issuer.
- Financial facts are grouped once by canonical concept and period before reconciliation, avoiding repeated full-ledger scans as issuer histories grow.
- Market adapter batches require timezone-aware retrieval timestamps, HTTPS provenance, canonical typed `Issuer` records and immutable warning tuples before they enter the global universe.
- Global universe snapshots validate typed issuer and coverage collections, unique issuer IDs, unique quarantine IDs and the invariant that an issuer cannot be both accepted and quarantined.
- Global universe construction accepts only a tuple/list of already validated adapter batches; malformed input collections fail before cross-source identity reconciliation.
- Market coverage aggregates now require immutable typed source-coverage tuples and reject records from another market.
- Source coverage records enforce typed names, immutable string-warning tuples and timezone-aware retrieval datetimes so coverage telemetry cannot silently accept malformed timestamps.
- Canonical issuer/listing models validate immutable typed listing and alias collections, trimmed identifiers, ISO-style country/currency fields and depositary-receipt ratio shape before registry reconciliation.
- Source registry configuration requires typed IDs/names/markets, a boolean enable flag, positive cadence, callable adapters and a tuple/list of definitions; invalid configuration is rejected before scheduling.
- Global discovery now persists all adjusted source-coverage records in one SQLite transaction. Invalid or duplicate coverage entries are rejected before writes, preventing partially updated coverage dashboards.
- Scheduler history is keyed through unambiguous source names, validates persisted timezone-aware timestamps, and rejects future or malformed attempts instead of silently suppressing refreshes.
- Adapter batches must come from the configured official source host and cannot claim a retrieval timestamp in the future.
- Issuer profiles apply a strict point-in-time cutoff: financial facts and FX rates retrieved after the profile's `as_of` date are excluded, as are later ClinicalTrials.gov study snapshots and later source-coverage observations. This prevents backtests and historical cards from leaking future information.
- Global issuer profile persistence automatically attaches source coverage for the issuer's domicile and listing countries when no explicit coverage map is supplied. Coverage is market-scoped and filtered to the profile's point-in-time date; unrelated market coverage is not presented as issuer coverage.
- SEC companyfacts ingestion now rejects malformed top-level payloads and validates typed fact identity, period dates, provenance host and retrieval timestamps. The shared SEC transport permits HTTPS SEC hosts only and validates contact user-agent, pacing and retry settings.
- ClinicalTrials.gov normalization validates nested protocol modules and API response metadata. Pagination reaching its configured page cap is now an explicit incomplete-result error rather than a silent truncated success.
- Sponsor alias ties have a dedicated `AMBIGUOUS_ALIAS_REVIEW` state; it remains a manual-review lead, never a confirmed ownership link.
- Market adapters can report the raw number of discovered records and the number rejected during source validation separately from accepted canonical issuers. Global coverage preserves these counts, including cross-source quarantine, so coverage is not overstated by pre-filtered adapter output.
- Coverage records reject discovery counts for unattempted sources. The global source runner marks batches with adapter-level or cross-source rejections as `PARTIAL`; a `SUCCESS` state describes successful retrieval, while accepted/rejected counts remain separately visible in the coverage record.
- Cross-market identifier records validate canonical identity fields, namespace-specific formats, provenance and validity windows. Identifier registry batch writes validate all typed inputs before mutation and preserve verified records against lower-confidence downgrades.
- Biotech triage now counts independent corroboration by distinct source hosts, not merely different URLs on the same publisher. Assessment objects enforce supported review states and typed evidence summaries; no triage state is a definitive biotech classification.
- EDINET and ESEF normalizers now preserve source rejection counts and validate nested payload shape, timestamp types and immutable typed evidence contracts. ESEF boolean flags are never inferred from generic truthiness (for example, the string `"false"` cannot become true).
- DART corporation batches now retain conflict-rejection counts, and the filing-list client rejects malformed response objects, invalid pagination metadata and silently truncated page-limited results. Runtime API keys, archive sizes, date formats and source provenance are validated.
- Provider-neutral listing-directory imports now validate typed source records, retrieval timestamps and explicit CSV column maps. Invalid listing rows, conflicting issuer keys, duplicate listings and ambiguous primary-listing assignments are reflected in adapter rejected-record coverage rather than silently disappearing.


## DART filing-document extraction and XBRL parsing
- `v36.dart.DartClient` can download one filing archive by its validated 14-digit receipt number, safely extract XML/XBRL members, and pass them through the shared bounded XBRL parser.
- ZIP member paths, file types, expanded size, member size and CRC integrity are checked before parsing; XML DTD/entity declarations are rejected by the shared parser.
- Parsed facts retain a source URL tied to the DART receipt and member path. This is document extraction, not yet a validated Korean financial-metric mapper.
- DART API access requires a runtime API key. Live authenticated filing downloads and representative issuer reports still need end-to-end validation.



## Official-source access and licensing gates (reviewed 2026-12-06)

A source appearing in the global inventory is not permission to automate access. Before enabling a production adapter, record the official endpoint or downloadable dataset, applicable terms/licence, permitted automation and storage, rate limits, attribution requirements, and a reproducible retrieval test. If these conditions are not documented, keep the source `NOT_CONFIGURED` and do not scrape its public website.

### Australia — ASX
- The ASX company directory currently exposes an “All ASX Listed Companies .csv” download and displays 1,833 directory entries. This establishes that a human-accessible directory/download exists; it does not by itself establish permission for unattended ingestion or republication.
- ASX website terms restrict copying/downloading content and prohibit spiders, screen scrapers, robots or similar automated access unless otherwise expressly permitted or ASX has given prior written consent. Market announcements are for private/personal investor use; commercial use requires express written authority.
- ASX Online Market Information Services describes subscription-based issuer/security data products and provides product documentation and information-services policy guidelines.
- Therefore: do not build a scraper against the directory or announcements pages. Obtain written permission / an appropriate data licence, or identify a separate source whose licence explicitly permits the intended automated use. Preserve the licence and attribution with each imported dataset.

### Canada — SEDAR+
- SEDAR+ public help documents browser-based profile and filing searches and document downloads.
- SEDAR+ Terms of Use expressly prohibit scraping and automated means to reproduce multiple pieces of public information; they also restrict automated searches and prohibit using public information to construct a database. The fact that a user can download individual documents or export search results in the UI is not permission for unattended bulk collection.
- Therefore: no automated SEDAR+ public-site crawler or bulk database ingestion is permitted by the current terms reviewed here. Keep SEDAR+ disabled unless written authorization or a separately documented permitted data channel is obtained. Do not treat UI export instructions as API documentation.

### Six-market implementation status and release gate
- USA / SEC: concrete read-only adapter exists; live access still requires a valid identifying User-Agent and operational validation.
- Europe / ESEF: bounded XBRL parsing and narrow IFRS candidate normalization exist; automatic issuer/document discovery across national Officially Appointed Mechanisms is not complete.
- Japan / EDINET: API client and document workflow exist; runtime credentials, live retrieval and listed-issuer reconciliation require validation.
- Australia / ASX: no automated adapter until permitted access and dataset licensing are established.
- Canada / SEDAR+: no automated public-site adapter under the terms reviewed; written authorization or an explicitly permitted alternative source is required.
- United Kingdom: FCA NSM browser search/export is not, by itself, a supported bulk API. Do not automate access to the NSM UI; identify an official permitted feed or issuer-authorized announcement channel and document its terms first.

These are integration gates, not claims that the markets are covered. A market can be marked operational only after an adapter has lawful documented access, verified issuer-universe inputs, representative filing retrieval, provenance retention, and passing fixture plus live smoke tests. Coverage must remain `NOT_CONFIGURED`, `UNKNOWN` or `PARTIAL` as appropriate until then.

Official references reviewed:
- ASX company directory: https://www.asx.com.au/markets/trade-our-cash-market/directory
- ASX website terms: https://www.asx.com.au/legals/terms-of-use.html
- ASX Online Market Information Services: https://www.asxonline.com/mia/
- SEDAR+ public access help: https://systems.securities-administrators.ca/onlinehelp/general-help/getting-started/general-public-access/
- SEDAR+ terms of use: https://systems.securities-administrators.ca/terms-of-use/
- SEDAR+ search/download help: https://systems.securities-administrators.ca/onlinehelp/general-help/search-sedar/search-and-download-documents/



### Denmark — Finanstilsynet OAM public read API
- The Danish FSA's technical information resource explicitly documents a **Public API** for data exhibited by its public OAM site and links to a Scalar API reference at `https://api.finanstilsynet.dk/ESAP_PublicAPI/v1/scalar/`.
- This is materially different from the OAM submission API: the public API is the read-side service intended to expose most OAM-submitted data; the submission API is for regulated filers/service providers.
- The API is represented as a separate Danish OAM source in the registry, but remains `NOT_CONFIGURED`. Official technical documentation says the ESAP API is OAuth/JWT protected and requires registration in Finanstilsynet CIAM to obtain a client ID and secret; the documented scope is `api://esap-api/.default`. The API documentation also says the user's entitlement to use/re-use the returned information remains the user's responsibility. Thus this is a documented read API, not an anonymous unauthenticated endpoint, and API access does not itself settle downstream reuse rights.
- The technical site distinguishes the production API from its test-environment Scalar reference. Do not copy test URLs into production configuration. The public read-side page links the Scalar documentation, but the Scalar page was not retrievable during this review; exact route names, query parameters, pagination, document retrieval and response schemas remain unverified. Keep the registry source disabled until the production OpenAPI contract, entitlement/re-use terms, stable issuer identifiers and fixture/live read-only tests are checked. No undocumented endpoint or query parameter is assumed.
- Official documentation: https://www.techinfo.dfsa.dk/web-service-specifications/public-api
- Public OAM search: https://www.finanstilsynet.dk/finansielle-temaer/kapitalmarked/selskabsmeddelelser
- Technical API documentation: https://api.finanstilsynet.dk/ESAP_PublicAPI/v1/scalar/


### United Kingdom — regulator and exchange access distinction
- The FCA states that the current NSM supports browser search, document viewing/download and CSV export, but its Publishing Hub FAQ says direct programmatic access to NSM datasets is not permitted; the FCA says the data are viewable through the website UI. The PIP submission API is for regulated information providers submitting issuer disclosures, not a public investor-data API.
- FCA MIRA is a planned future service that is intended to include bulk programmatic access. The FCA's October 2026 update says further details will follow; do not code against an undocumented future API or infer that it is live.
- The London Stock Exchange's issuer/instrument report page exposes downloadable issuer and instrument lists, but the LSE website disclaimer prohibits programmatic/scripted/mechanical access to the website and its information. LSEG website terms also prohibit automated access and bulk downloads. The availability of a human-clickable XLSX file is not authorization for an automated scanner to retrieve it.
- Therefore: the UK adapter remains disabled until an official permitted feed, written licence/permission, or documented public API is available. The FCA PIP submission API must not be repurposed as an issuer-data source.

### Europe — ESAP and national OAM distinction
- The European Commission confirms that each EU country has a national OAM for regulated issuer disclosures; ESMA publishes the list/access points. ESEF XHTML/XBRL parsing is downstream of finding and lawfully retrieving those documents.
- ESMA's first-phase ESAP collection from OAMs and national competent authorities began 10 July 2026, but the public ESAP platform is scheduled to become accessible in July 2027. Do not treat ESAP as an already-live public bulk API in December 2026.
- Individual OAMs (for example, Luxembourg's LuxSE OAM and Austria's OeKB OAM) provide public browser search. Their existence does not establish common API semantics, automated retrieval rights, a shared issuer universe, or a uniform licence. Each OAM requires its own access/terms review before enabling an adapter.
- The European implementation should therefore be a provider registry with per-OAM capability and permission metadata, not one assumed pan-European crawler. Keep an OAM disabled until its official retrieval method, terms, stable issuer identifiers and representative ESEF document test are documented.

Additional official references:
- FCA NSM current access and planned MIRA API: https://www.fca.org.uk/markets/primary-markets/regulatory-disclosures/national-storage-mechanism
- FCA Publishing Hub FAQ (programmatic access restrictions): https://data.fca.org.uk/artefacts/PUBLISHING_HUB_FAQs_v0.1.pdf
- FCA Primary Market Bulletin 67 (MIRA roadmap): https://www.fca.org.uk/publications/newsletters/primary-market-bulletin-67
- London Stock Exchange issuer and instrument reports: https://www.londonstockexchange.com/en/reports/issuers-and-instruments
- London Stock Exchange disclaimer: https://www.londonstockexchange.com/en/disclaimer
- LSEG website terms: https://www.lseg.com/en/policies/website-terms-of-use
- European Commission OAM and ESAP overview: https://finance.ec.europa.eu/financial-markets/company-reporting-and-auditing/company-reporting/transparency-requirements-listed-companies_en
- ESMA ESAP first-phase collection announcement: https://www.esma.europa.eu/press-news/esma-news/esma-launches-data-collection-under-first-phase-esap
- ESMA Registers help: https://registers.esma.europa.eu/publication/helpPage
- Luxembourg OAM search: https://www.luxse.com/issuer-services-overview/oam/oam-search
- Austria OeKB OAM: https://www.oekb.at/en/capital-market-services/notifications-and-filing-documents/notifications-of-listed-issuers-oam.html


Additional Danish OAM technical references:
- Public API and Scalar link: https://www.techinfo.dfsa.dk/web-service-specifications/public-api
- OAM-ESAP API specification, OAuth/JWT security, CIAM registration and reuse declaration: https://www.techinfo.dfsa.dk/web-service-specifications
- Production cut-over guidance: https://www.techinfo.dfsa.dk/going-into-production-for-oam-esap


### EDINET API v2 transport verification (2026-12-06)
- The current official EDINET API v2 specification confirms the document-list endpoint is `GET https://api.edinet-fsa.go.jp/api/v2/documents.json` with `date` in `YYYY-MM-DD`, optional `type=2` for document list plus metadata, and mandatory `Subscription-Key`; document retrieval uses `/api/v2/documents/{docID}` and mandatory `type` plus the same key.
- The official FAQ says the API requires an issued API key, recommends document-list requests no more often than approximately once per minute, and warns that access restrictions may be applied under load. The current client applies a more conservative shared minimum interval of 3.5 seconds; production deployment should still tune its scheduler to daily/low-frequency retrieval and respect any operational restrictions.
- The current client validates canonical HTTPS hosts and paths, limits response and expanded archive sizes, validates ZIP CRC, and does not expose a public unauthenticated route. It does **not** yet implement transient HTTP retry/backoff; that remains an explicit hardening item rather than a claimed feature.
- Official sources: [EDINET API v2 specification — document list](https://disclosure2dl.edinet-fsa.go.jp/guide/static/disclosure/download/ESE140206.pdf#page=39), [document retrieval](https://disclosure2dl.edinet-fsa.go.jp/guide/static/disclosure/download/ESE140206.pdf#page=75), [EDINET API FAQ](https://disclosure2dl.edinet-fsa.go.jp/guide/static/disclosure/WZEK0090_001.html), [EDINET terms](https://disclosure2dl.edinet-fsa.go.jp/guide/static/disclosure/WZEK0030.html).
