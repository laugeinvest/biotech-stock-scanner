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
