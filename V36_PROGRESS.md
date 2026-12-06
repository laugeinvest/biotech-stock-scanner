# V36 development progress ledger

This ledger counts completed, independently verifiable work only. A step is not counted for repeated calls, waiting, or speculative implementation. Status is due only when the cumulative count reaches 100.

## Completed steps


21. Re-resolved repository refs before the run and confirmed `v36-super-intelligence` is the active V36 work branch at the start of this run; `main`, `v35-global-engine` and `v36-global-engine` were not modified. Evidence: GitHub branches API, 2026-12-06.
22. Audited the EDINET v2 client transport implementation: it uses the canonical document-list and document-retrieval paths, runtime Subscription-Key, shared request pacing, HTTPS host/path validation, bounded response reads, expanded ZIP size checks and CRC validation. Evidence: `v36/edinet.py` at prior head `e6a9d2dd3183674d4ebf155098a9983ba6cc58c3`.
23. Verified the official EDINET API v2 specification's document-list method, endpoint, `date` format, `type=2` payload option and mandatory Subscription-Key. Evidence: https://disclosure2dl.edinet-fsa.go.jp/guide/static/disclosure/download/ESE140206.pdf#page=39 (retrieved 2026-12-06).
24. Verified the official document retrieval endpoint and supported document `type` values, including the filing body/XBRL package. Evidence: https://disclosure2dl.edinet-fsa.go.jp/guide/static/disclosure/download/ESE140206.pdf#page=75 (retrieved 2026-12-06).
25. Verified the official EDINET FAQ requires an issued API key, recommends document-list access at roughly one-minute intervals or less frequently, and warns that rate/access restrictions may be imposed under load. Evidence: https://disclosure2dl.edinet-fsa.go.jp/guide/static/disclosure/WZEK0090_001.html (retrieved 2026-12-06).
26. Verified the official EDINET terms and FAQ permit commercial use subject to EDINET and Japanese public-data terms, with source attribution and processing disclosure requirements. Evidence: https://disclosure2dl.edinet-fsa.go.jp/guide/static/disclosure/WZEK0030.html and https://disclosure2dl.edinet-fsa.go.jp/guide/static/disclosure/WZEK0090_001.html.
27. Updated the V36 README with the verified EDINET v2 request contract, rate guidance, current transport safeguards and the explicit missing retry/backoff limitation. Evidence: commit `09ac4300b441637912e1604d7c9e3b1654b08ae0`, `v36/README.md`.
28. Compared the implementation against the official API FAQ and confirmed transient HTTP retry/backoff is not implemented; recorded it as outstanding rather than overstating adapter resilience. Evidence: `v36/edinet.py` and README at commit `09ac4300b441637912e1604d7c9e3b1654b08ae0`.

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
14. Re-resolved all repository branch refs and confirmed `v36-super-intelligence` is the current working branch at `896a5de3bb49feb244b3db985767de4416ede5fb`; left all other branches untouched. Evidence: GitHub branches API, 2026-12-06.
15. Audited the current source catalog and confirmed only SEC/EDINET/DART have concrete runtime factories; ASX, SEDAR+, UK and EU remain catalog-only and no market coverage is falsely enabled. Evidence: `v36/global_sources.py` and `v36/regulator_adapters.py` at head `896a5de3bb49feb244b3db985767de4416ede5fb`.
16. Verified the Danish OAM Public API documentation explicitly requires OAuth/JWT with CIAM-issued client ID and secret, and specifies scope `api://esap-api/.default`; this rules out treating it as anonymous public HTTP. Evidence: https://www.techinfo.dfsa.dk/web-service-specifications, reviewed 2026-12-06.
17. Verified Finanstilsynet assigns responsibility for entitlement to use/re-use API information to the API user; access credentials alone do not prove redistribution permission. Evidence: https://www.techinfo.dfsa.dk/web-service-specifications, reviewed 2026-12-06.
18. Verified the official documentation distinguishes a test-environment Scalar reference from production API deployment; the exact Scalar contract was not retrievable in this run, so no route, pagination or payload contract was guessed. Evidence: https://www.techinfo.dfsa.dk/web-service-specifications and https://www.techinfo.dfsa.dk/going-into-production-for-oam-esap, reviewed 2026-12-06.
19. Checked GitHub Actions after the README access-gate update at commit `f74521b59ad658b53936447787b9aac8aed5f3c5`; both V36 isolated engine tests and V36 Super Intelligence Tests were triggered and were still in progress at the final check. Evidence: GitHub Actions runs `47623507731` and `47623507547`, 2026-12-06.

20. Re-checked the two V36 Actions workflows after the prior documentation commit: both runs `47623507731` (isolated engine) and `47623507547` (Super Intelligence) completed successfully on `f74521b59ad658b53936447787b9aac8aed5f3c5`. Evidence: GitHub Actions run records, 2026-12-06.

## Cumulative completed steps

**31 / 100**

## Outstanding verification

- The source-access documentation commit `f74521b59ad658b53936447787b9aac8aed5f3c5` has green CI in both V36 workflows. The later progress-ledger-only commits are not yet associated with a CI run.
- Inspect the published Danish OAM production OpenAPI/Scalar schema before implementing any read client. OAuth client credentials, JWT scope and re-use declaration are now documented, but exact routes, query, pagination and payload contracts have not been validated.
- Implement bounded transient HTTP retry/backoff for EDINET and add deterministic tests; keep daily scheduling below the official service's advised access frequency.


29. Implemented bounded retry handling in the EDINET HTTP client for transient HTTP statuses (408, 425, 429, 500, 502, 503, 504) and transport timeouts/connection failures, with capped exponential backoff and capped Retry-After handling. Permanent HTTP errors are re-raised immediately; existing shared request pacing and response limits remain in place. Evidence: commit `644e1791f3a614274dcfe0ee143bbec61239dbc7`, `v36/edinet.py`.
30. Added deterministic regression coverage for transient 503 retry, a server-provided Retry-After value capped at the configured maximum, no retry for 403, and invalid retry configuration. Evidence: commit `7ce5627c9757d2ee52bb450c0583b41ac5568711`, `tests/test_v36_edinet.py`.
31. Verified both V36 GitHub Actions workflows were triggered by the EDINET retry implementation and test commits; the final-head runs on `7ce5627c9757d2ee52bb450c0583b41ac5568711` were still running at the check. Earlier intermediate runs were superseded/cancelled by the workflow concurrency policy. Evidence: runs `47641527290` and `47641527261`, checked 2026-12-06.


32. Verified the EDINET retry implementation and its original regression suite passed both V36 GitHub Actions workflows on commit `7ce5627c9757d2ee52bb450c0583b41ac5568711`. Evidence: Actions runs `47641527290` (Super Intelligence) and `47641527261` (isolated engine), both completed successfully on 2026-12-06.
33. Added deterministic regression tests for retrying a transient transport `URLError` and stopping exactly after the configured retry budget, including expected exponential delays. Evidence: commit `02ae53ca1a34b17b811387da159cd08e20282a46`, `tests/test_v36_edinet.py`.

## Cumulative completed steps

**37 / 100**

## Outstanding verification

- The transport retry test correction is committed at `8e9c3957c2485eaa49acfad7f55c4a4ff359a4a1`. Both V36 Actions workflows must complete successfully on this corrected head before it is considered verified.
- The V36 runtime EDINET adapter still produces issuer candidates from filings, not verified exchange-listed biotech issuers. Listing verification and biotech classification remain separate required stages.
- Inspect the published Danish OAM production OpenAPI/Scalar schema before implementing any read client; exact routes, query, pagination and payload contracts remain unverified.


34. Inspected both failing CI job logs for commit `02ae53ca1a34b17b811387da159cd08e20282a46`; isolated the sole failure to a test expectation that ignored the EDINET client's independent 3.5-second service-wide pacing sleeps. Both jobs had 791 passing regression tests and one failing test; the 72 unit tests passed. Evidence: Actions runs `47645720902` and `47645720916`, job logs, 2026-12-06.
35. Corrected the retry-budget regression test to distinguish retry backoff delays (0.5s, 1.0s) from the two required service pacing delays (at least 3.5s), preserving assertions for exactly three network attempts. Evidence: commit `8e9c3957c2485eaa49acfad7f55c4a4ff359a4a1`, `tests/test_v36_edinet.py`.

36. Inspected both failed Actions job logs for corrected commit `8e9c3957c2485eaa49acfad7f55c4a4ff359a4a1`; identified the remaining deterministic-test defect: a real monotonic clock made a 3.5s EDINET pacing sleep appear just below the threshold. Evidence: runs `47648929255` and `47648929241`, failure output, 2026-12-06.
37. Froze `time.monotonic` in the retry-budget test so the independent EDINET 3.5s pacing interval is deterministic while retaining exact assertions for retry delays and request count. Evidence: commit `df583d62cc7f490949df3c1db5d6d14ecff4ac17`, `tests/test_v36_edinet.py`.

## Cumulative completed steps

**37 / 100**

## Outstanding verification

- Verify both V36 Actions workflows on `df583d62cc7f490949df3c1db5d6d14ecff4ac17`; prior runs failed on the now-corrected timing assertion.
- EDINET still yields filing-derived issuer candidates, not independently exchange-verified listed biotech issuers.
- The Danish OAM production OpenAPI/Scalar contract (routes, pagination, payload) remains unverified; do not implement from guessed endpoints.

38. Verified ASX's official company directory exposes an “All ASX Listed Companies .csv” download link and identifies a biotech/life-sciences industry category, but ASX website terms prohibit spiders/scrapers and commercial use without express written authority; the directory page is not itself a documented API. No automated CSV ingestion was enabled because commercial scanner reuse permission is not established. Evidence: https://www.asx.com.au/markets/trade-our-cash-market/directory.html and https://www.asx.com.au/legals/terms-of-use.html, reviewed 2026-12-06.

## Cumulative completed steps

**38 / 100**

## Outstanding verification

- Verify both V36 Actions workflows on `df583d62cc7f490949df3c1db5d6d14ecff4ac17`; prior corrected-test run failed because monotonic clock jitter made the pacing assertion nondeterministic.
- ASX directory CSV is an official download, not a documented API; automated commercial reuse remains blocked pending explicit permission/licence.
- EDINET issuer candidates still require independent exchange listing verification and biotech classification.
- Danish OAM production OpenAPI/Scalar routes, pagination and payload contract remain unverified.


39. Verified both V36 GitHub Actions workflows on corrected commit `df583d62cc7f490949df3c1db5d6d14ecff4ac17`: isolated engine tests and Super Intelligence Tests both completed successfully. Evidence: runs `47654118573` and `47654118554`, GitHub Actions, 2026-12-06.

40. Verified SEDAR+ Public Website Terms of Use: automated scraping/searching and building a database or commercial product from Public Website content are prohibited absent separate written permission; public profiles/filings are viewable through the UI but this does not establish a supported bulk/API feed. No SEDAR+ scraper or guessed API was implemented. Evidence: https://systems.securities-administrators.ca/terms-of-use/ and https://systems.securities-administrators.ca/onlinehelp/filings/view-a-filing/find-and-view-a-submitted-filing/, reviewed 2026-12-06.

41. Verified an official UK alternative for issuer identity: Companies House exposes a documented authenticated read-only Public Data REST API with globally unique company resources; its daily company-data bulk snapshot is also officially downloadable. This is corporate-register identity data, not proof of exchange listing, so UK listing status must be joined only from a separately licensed/official listing source. FCA NSM FAQ separately says direct programmatic access to NSM datasets is not permitted; UK FIRDS/FITRS APIs are distinct datasets. Evidence: https://developer.company-information.service.gov.uk/overview, https://developer.company-information.service.gov.uk/authentication/, https://www.gov.uk/guidance/companies-house-data-products, and https://data.fca.org.uk/artefacts/PUBLISHING_HUB_FAQs_v0.1.pdf, reviewed 2026-12-06.

## Cumulative completed steps

**41 / 100**

## Outstanding verification

- Implement a bounded Companies House read-only company identity adapter only after confirming API product scope and runtime credential handling; do not infer listed status from incorporation.
- SEDAR+ automated ingestion remains blocked absent written permission or a separately documented licensed data product/API.
- ASX CSV is an official download, not a documented API; automated commercial reuse remains blocked pending explicit permission/licence.
- EDINET issuer candidates still require independent exchange listing verification and biotech classification.
- Danish OAM production OpenAPI/Scalar routes, pagination and payload contract remain unverified.
