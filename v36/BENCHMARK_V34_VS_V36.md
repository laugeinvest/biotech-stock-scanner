# V34 vs V36 benchmark — initial evidence report

**Assessment date:** 2026-12-04  
**Purpose:** determine whether V36 can replace the current V34 production scanner.

## Executive result

**No winner can yet be declared.** V36's new research modules pass automated tests, but V36 is not yet connected to a separate daily-scan execution path. The current `daily_scan.py` and `app.py` files on `main` and `v36-global-engine` have identical Git blob SHAs. Therefore, the daily output generated from those files is not an independent V36 result.

## V34 baseline — actual saved production artifact

Source: GitHub Actions run 47403098820, artifact `biotech-scan-v34-37`, generated 2026-12-04. The CSV contains 388 rows and 174 columns.

| Measure | Observed result |
|---|---:|
| Issuer rows | 388 |
| Unique tickers | 388 |
| Unique company names | 388 |
| USA listings | 300 |
| Australia ASX listings | 88 |
| Company and ticker populated | 100.0% |
| SEC cash populated | 68.8% |
| Runway populated | 53.6% |
| Best verified clinical phase populated | 52.3% |
| ClinicalTrials query status populated | 100.0% |
| Dilution audit status populated | 100.0% |

### Market coverage gap

The saved V34 artifact contains only USA and Australia. In this artifact, SEC cash, runway and best verified phase are all missing for the 88 ASX rows. This is a material gap, not evidence that the companies have no cash or no trials.

The previous 100-company stratified audit (80 USA, 20 ASX) recorded:
- 100% company/ticker identity.
- 73% SEC cash and 55% runway across the sample.
- 55% verified clinical phase.
- 100% CTG query status and dilution audit status fields.
- 18.2% average V33 evidence confidence and 27.0 average V33 opportunity score.

A populated audit-status field is not proof of a fully reconciled cap table. A query-status field is not proof of complete or correctly attributed clinical-trial coverage.

## V36 automated validation

The latest V36 Actions run for commit `a67f30530c7529ddb4ca119193d4416331697f4e` completed successfully:
- V36 unit-test step: success.
- V35 regression-test step: success.
- The combined V35 suite reported 62 tests, with 8 opt-in live tests skipped.

V36 modules currently tested include conservative sector classification, sponsor-link candidate handling, issuer evidence profiles and instrument-level dilution calculation. These tests validate module behavior; they do not measure live issuer coverage or prove that V36 extracts more correct financial/clinical facts than V34.

## Why this is not yet a fair head-to-head

The current V36 branch still shares the exact same `daily_scan.py` and `app.py` blobs as `main`. V36's new modules are not yet wired into a separately runnable scanner and did not generate the saved V34 CSV. No V36 output exists for the same 388 issuers and same as-of date.

Consequently:
- V34 has measured production-artifact coverage.
- V36 has passing module tests but no comparable production scan output.
- A claim that V36 is already better would be unsupported.

## Gate to declare V36 the winner

1. Wire V36 modules into an isolated V36 scan command; do not alter main/V34.
2. Run the exact same 388-company input set (plus a separate global-universe discovery test) through V34 and V36 at the same as-of time.
3. Compare identity resolution, duplicate/ADR handling, cash, burn, runway, clinical phase/trial attribution, instrument-level dilution, provenance and false-positive rates.
4. Manually adjudicate a stratified sample against original filings and trial-registry records.
5. Require V36 to improve material quality/coverage without increasing false positives, and require successful CI plus live-source checks.

**Decision:** keep V34 as production baseline for now; continue V36 as the challenger engine. This is a testing status, not a recommendation to stop V36 development.

## V36 implementation update (2026-12-04)

An isolated universe-level pipeline is now available at `v36/pipeline.py` with CLI entry point `python -m v36.scan`. It evaluates normalized issuer records, links trial sponsors against the full supplied issuer universe (so cross-issuer collisions remain ambiguous), creates evidence-gated profiles and attaches conservative dilution results. It writes a reproducible JSON report.

CI on the current V36 branch head passed: 36 V36 tests and 62 V35 regression tests (8 opt-in live tests skipped). This establishes that the orchestration layer is executable and regression-tested. It still does not establish a V36 global discovery universe or a head-to-head scan result: the pipeline currently requires normalized issuer/trial input, and no comparable V36 report has yet been generated for the 388 V34 baseline rows.
