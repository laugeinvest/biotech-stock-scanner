# V36 development progress ledger

This ledger counts completed, independently verifiable work only. A step is not counted for repeated calls, waiting, or speculative implementation. Status is due only when the cumulative count reaches 100.

## Completed steps

1. Re-resolved repository branch refs and confirmed the active working branch is `v36-super-intelligence`; `main`, `v35-global-engine` and `v36-global-engine` were left untouched. Evidence: GitHub refs API, 2026-12-06.
2. Audited the V36 recursive tree to confirm the existing regulator, source registry, global discovery and test modules before making changes. Evidence: tree at prior V36 head `6b46024ecd43ed842b7e46ad1088f6dbdcaf43a1`.
3. Inspected `v36/regulator_adapters.py`; concrete runtime adapters exist for SEC, EDINET and DART only, and require runtime credentials/configuration. Evidence: source file at the prior V36 head.
4. Inspected `v36/source_registry.py` and confirmed the registry enables only injected adapter factories and validates HTTPS source URLs and credential variable names. Evidence: source file at the prior V36 head.
5. Inspected `v36/global_sources.py` and confirmed ASX, SEDAR+, UK and EU were catalog entries rather than operational adapters. Evidence: source file at the prior V36 head.
6. Inspected the V36 Super Intelligence workflow and confirmed its regression suite runs unit tests, pytest regressions and compileall on V36 changes. Evidence: `.github/workflows/v36_super_intelligence.yml`.
7. Verified ESMA's first-phase ESAP collection started 10 July 2026 while public platform access is scheduled by July 2027; ESAP must not be treated as a public production API in December 2026. Evidence: https://www.esma.europa.eu/press-news/esma-news/esma-launches-data-collection-under-first-phase-esap
8. Verified the FCA NSM FAQ states direct programmatic access to NSM datasets is not permitted, while MIRA's bulk API is a future planned service. Evidence: https://data.fca.org.uk/artefacts/PUBLISHING_HUB_FAQs_v0.1.pdf and https://www.fca.org.uk/publications/newsletters/primary-market-bulletin-67
9. Verified the London Stock Exchange website disclaimer prohibits programmatic/scripted/mechanical access, so downloadable UI files do not establish permission for an automated adapter. Evidence: https://www.londonstockexchange.com/en/disclaimer
10. Verified the Danish FSA technical site explicitly documents a public read API exposing most public OAM data and links its Scalar reference. Evidence: https://www.techinfo.dfsa.dk/web-service-specifications/public-api
11. Added the Danish OAM Public API as a distinct, disabled registry source with its official API base URL; no undocumented endpoint or adapter was fabricated. Evidence: commit `9f82ceea69ac06d5be7f4b00e5a7ef82c8a895fa`, `v36/global_sources.py`.
12. Added a regression test asserting the Danish OAM source is catalogued with market DK and remains disabled until a tested adapter is supplied. Evidence: commit `50b551b3d081d3f506bdedd772477f7aeb8cdcce`, `tests/test_v36_global_sources.py`.
13. Documented the Danish public read API versus submission API distinction, the official Scalar schema URL, and the explicit implementation gate. Evidence: commit `d2115d8da87258c929a83e580d43d08490061ce4`, `v36/README.md`.

## Cumulative completed steps

**13 / 100**

## Outstanding verification

- CI for head `d2115d8da87258c929a83e580d43d08490061ce4` was queued/in progress at ledger creation; record its final result only after checking GitHub Actions.
- Inspect the published Danish OAM Scalar/OpenAPI schema before implementing any read client. The public API's existence is verified, but route, query, pagination and payload contracts have not yet been validated.
