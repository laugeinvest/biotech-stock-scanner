# V35 Global Biotech Intelligence Engine

V35 is a modular research and evidence engine. It is not yet a production global scanner. This package establishes strict data contracts and source adapters before broad market coverage is claimed.

## Design principles
- Issuer identity is separate from ticker/listing identity; ADRs, secondary listings and share classes must not be double-counted.
- Every material fact carries source, retrieval time, source URL and extraction method.
- Missing or incomparable values remain unknown; they are never coerced to zero.
- Clinical trial sponsor matches are classified as exact or review-required; fuzzy matches never silently become verified company assets.
- Opportunity score, financial risk, evidence confidence and data coverage are separate dimensions.
- Fully diluted share count requires instrument-level reconciliation; filing keyword hits are not a share count.

## Current adapters
- SEC EDGAR: ticker/CIK mapping, submissions and companyfacts retrieval.
- ClinicalTrials.gov API v2: sponsor search, trial normalization and conservative sponsor matching.

## Not yet implemented
Global exchange issuer masters, ESEF/OAM, EDINET, SEDAR+, ASX primary-source ingestion, corporate-action/ADR resolution, instrument-level dilution reconciliation, validated FX normalization, and full daily orchestration. Do not claim global market coverage until these adapters have reproducible source-level tests.

## Run tests
Run: python -m unittest discover -s v35/tests -v
