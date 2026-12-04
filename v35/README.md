# V35 Global Biotech Intelligence Engine

V35 is a modular research and evidence engine. It is not yet a production global scanner. This package establishes strict data contracts and source adapters before broad market coverage is claimed.

## Design principles
- Issuer identity is separate from ticker/listing identity; ADRs, secondary listings and share classes must not be double-counted.
- Every material fact carries source, retrieval time, source URL and extraction method.
- Missing or incomparable values remain unknown; they are never coerced to zero.
- Clinical trial sponsor matches are classified as exact or review-required; fuzzy matches never silently become verified company assets.
- Opportunity score, financial risk, evidence confidence and data coverage are separate dimensions.
- Fully diluted share count requires instrument-level reconciliation; filing keyword hits are not a share count.

## Current adapters and tested capabilities
- **SEC EDGAR (live smoke-tested):** official exchange-listed issuer/security directory, CIK normalization, submissions and companyfacts retrieval. The directory is a US-listed seed universe, not a biotech-only universe. SEC SIC codes now produce cautious biopharma, biological-research and adjacent-medtech screening buckets; SIC is only a candidate signal and requires review.
- **ClinicalTrials.gov API v2 (live smoke-tested):** sponsor search, trial normalization and conservative sponsor matching.
- **Japan FSA EDINET API v2 (contract-tested):** date-based filing metadata retrieval, issuer/listing seed records, and UTF-16 tab-delimited XBRL-to-CSV ZIP extraction. Japan Corporate Number is preferred for cross-registry identity; EDINET filer code is a fallback. Security codes are not guessed into exchange MICs. API key required; live EDINET ingestion has not yet been verified.
- **Companies House (mock/contract-tested):** UK company search/profile/filing-history client; API key required. Live ingestion not yet verified.
- **ESEF:** XHTML/Inline XBRL parser now handles continuation chains and ZIP report packages. A public filings.xbrl.org year-index discovery adapter and live index smoke test are added. This is a third-party index sourced from national OAMs, not a complete OAM replacement; coverage gaps and ingestion delays remain.
- **Canada SEDAR+ and Australia ASX:** official public discovery entry points. Live smoke tests confirm the public SEDAR+ portal and ASX announcements page respond; no automated issuer/document ingestion claimed.

## Live source test status\n- Live CI checks currently verify SEC issuer directory/submissions/companyfacts, ClinicalTrials.gov sponsor search, ASX public announcements page, and SEDAR+ public portal reachability.\n- Companies House and EDINET live API tests are wired into CI but skipped unless `COMPANIES_HOUSE_API_KEY` and `EDINET_API_KEY` GitHub Actions secrets are configured. Current CI has not verified either authenticated source.\n- ESEF package and index tests use controlled fixtures; a live public year-index test now verifies discovery, but a real issuer report download and fact extraction is still required.\n\n## Import and persistence
- Source-neutral issuer import gate validates authoritative identifiers, HTTPS provenance, and listing identity.
- Issuer and listing records are deduplicated separately; ticker alone never identifies an issuer.
- Validated issuer imports can be persisted with identifier mappings and source evidence in SQLite.
- Identity conflicts and malformed records are surfaced rather than silently merged.

## Not yet implemented / not yet proven
A production-quality global biotech universe still requires official issuer-master ingestion for all target exchanges, ESEF/OAM issuer discovery, live EDINET and Companies House source tests, automated SEDAR+ and ASX primary-source ingestion, corporate-action/ADR/share-class reconciliation, instrument-level dilution reconciliation, validated FX normalization, global biotech classification, and full daily orchestration. Do not claim global market coverage until each market has reproducible source-level tests and a meaningful verified issuer sample.

## Run tests
Run: `python -m unittest discover -s v35/tests -v`
