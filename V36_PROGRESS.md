# V36 development progress ledger

This ledger counts completed, independently verifiable work only. A step is not counted for repeated calls, waiting, or speculative implementation. Status is due only when the cumulative count reaches 100.

## Completed steps

49. Retrieved both failed GitHub Actions job logs for Companies House commit `7ab1417940a0dc05c1e03a3f7cb28f0b2242d0dc`; isolated the single failing assertion to API-key newline validation, while all 798 other regression tests passed. Evidence: Actions runs `47674672514` and `47674672422`, jobs `146161657120` and `146161686349`, 2026-12-06.
50. Fixed the Companies House API-key validation to reject actual CR/LF characters rather than the literal characters `r` and `n`; this allows valid keys such as the fixture `runtime-key` while retaining newline-injection protection. Evidence: commit `68962c4c8c445ed263c05afb0fa8f4b0d5c9ad4d`, `v36/companies_house.py`.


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


42. Verified Companies House Public Data API authentication for UK company-data GET requests: API key via HTTP Basic auth, with API key as username and blank password; OAuth is not required for these public-data GETs. Runtime secret required; no credential stored in repository. Evidence: https://developer.company-information.service.gov.uk/authentication/ and https://developer-specs.company-information.service.gov.uk/companies-house-public-data-api/reference/search/search-companies, reviewed 2026-12-06.
43. Verified the exact documented Companies House company-search contract: GET /search/companies, required q, optional items_per_page and start_index, API-key authentication. This is a bounded paginated search endpoint, not a listing/exchange directory. Evidence: https://developer-specs.company-information.service.gov.uk/companies-house-public-data-api/reference/search/search-companies, reviewed 2026-12-06.
44. Verified the exact documented Companies House company-profile contract: GET /company/{companyNumber}, API-key authentication, and a stable company-number path key. It supplies corporate-register identity only; it cannot establish a security listing or biotech classification. Evidence: https://developer-specs.company-information.service.gov.uk/companies-house-public-data-api/reference/company-profile/company-profile, reviewed 2026-12-06.
45. Verified Companies House published rate limit: 600 requests per five-minute period, with HTTP 429 on excess and explicit warning against attempts to bypass limits. Any future client must remain below this ceiling and treat 429 with bounded backoff. Evidence: https://developer.company-information.service.gov.uk/developer-guidelines/, reviewed 2026-12-06.
46. Re-checked latest Actions history for the active V36 branch: both V36 workflows pass on df583d62cc7f490949df3c1db5d6d14ecff4ac17 (runs 47654118573, 47654118554); the branch head progress-ledger commit 7221bce4e58609086bb3bdfb12ac65189205da64 has no associated push run. Evidence: GitHub Actions runs API, 2026-12-06.



56. Audited the EDINET transport regression suite against the active client: fixture coverage exercises transient HTTP 503 with capped Retry-After, permanent 403 without retry, network failure, retry budget exhaustion, global 3.5-second pacing, response-size caps and ZIP expansion bounds. No duplicate transport implementation is needed for EDINET. Evidence: `tests/test_v36_edinet.py` and `v36/edinet.py` at branch head `a0af05baa66cea21440508723f4dd1658dfe35e6`, reviewed 2026-12-06.
57. Audited the existing ESEF normalization contract: parsed Inline XBRL facts retain source URL, retrieval time, contexts, units and raw/numeric values, while issuer-specific concepts are explicitly not semantically mapped. This is a parser/normalizer, not a discovery or issuer-listing adapter. Evidence: `v36/esef.py` and `tests/test_v36_esef.py` at branch head `a0af05baa66cea21440508723f4dd1658dfe35e6`, reviewed 2026-12-06.
58. Re-verified runtime registry wiring: only SEC, EDINET and DART factories are currently supplied by `configured_regulator_factories()`; the ESEF, Danish OAM, ASX, SEDAR+ and UK catalog entries remain disabled without injected adapters. This confirms no accidental market-coverage claim from catalog presence. Evidence: `v36/regulator_adapters.py`, `v36/global_sources.py`, `v36/source_registry.py` and `tests/test_v36_global_sources.py` at branch head `a0af05baa66cea21440508723f4dd1658dfe35e6`, reviewed 2026-12-06.

61. Verified the European Securities and Markets Authority's own ESEF Toolkit README identifies filings.xbrl.org as its underlying filing metadata source, but explicitly warns that the index is best-efforts and not complete; it directs users to national OAMs for authoritative original filings. The index documentation states no current use restrictions, so it may be evaluated only as a secondary discovery aid, never as complete official EU coverage. Evidence: https://github.com/European-Securities-Markets-Authority/esef_toolkit/blob/main/README.md and https://filings.xbrl.org/docs/about (reviewed 2026-12-07).

## Cumulative completed steps

**61 / 100**

## Outstanding verification

- Companies House identity search client and fixture tests are added; both V36 CI workflows pass on the validation-fix commit. A live smoke test still requires a runtime API key; no key is stored in the repository. The client returns company-register identity candidates only, not exchange listings.
- FCA Official List and LSE issuer/instrument XLSX are potential UK listing references, but automated-access/reuse rights and a stable supported delivery contract still need confirmation; do not enable a UK adapter until then.
- SEDAR+ automated ingestion remains blocked absent written permission or a separately documented permitted data product/API.
- ASX CSV automated reuse remains blocked pending explicit permission/licence.
- EDINET issuer candidates still require independent exchange listing verification and biotech classification.
- Danish OAM production OpenAPI routes, pagination and payload contract remain unverified.
- The current ledger-only branch head has no CI run; rerun/verify workflows after the next concrete code change.


47. Implemented `v36/companies_house.py`: read-only official Companies House search API client with runtime Basic-auth key injection, canonical HTTPS host enforcement, bounded page count/page size, response byte cap, finite timeout, transient-only retries and capped Retry-After/backoff. Returns stable company-number candidates with retrieval timestamp and source URL; explicitly does not claim exchange listing. Evidence: commit `8b0d838f6b527a123dab2d1cf9af2ee7a3cb6550`; official contracts https://developer-specs.company-information.service.gov.uk/companies-house-public-data-api/reference/search/search-companies and https://developer.company-information.service.gov.uk/authentication/.
48. Added fixture-driven tests for Basic auth, pagination bounds, deduplication, provenance, response cap, runtime configuration validation, bounded 429 retry, and no retry on 403. Evidence: commit `7ab1417940a0dc05c1e03a3f7cb28f0b2242d0dc`, `tests/test_v36_companies_house.py`. Initial CI runs `47674672422` and `47674672514` exposed the validation regression.


51. Verified the V36 Super Intelligence workflow passed after the Companies House API-key validation fix. Evidence: GitHub Actions run `47680591079`, head commit `68962c4c8c445ed263c05afb0fa8f4b0d5c9ad4d`, completed 2026-12-06.
52. Verified the V36 isolated engine tests passed on the same fix commit. Evidence: GitHub Actions run `47680591054`, head commit `68962c4c8c445ed263c05afb0fa8f4b0d5c9ad4d`, completed 2026-12-06.


53. Audited the active V36 runtime wiring after the Companies House client passed CI. Confirmed `configured_regulator_factories()` and `build_runtime_global_registry()` still wire only SEC, EDINET and DART; Companies House is not integrated as a UK listed-issuer adapter. Kept it out of the runtime registry rather than misclassifying UK company-register identities as exchange listings. Evidence: `v36/regulator_adapters.py`, `v36/global_sources.py`, `v36/companies_house.py` and `tests/test_v36_global_sources.py` at branch head `3cc8a855dce76497f3e325e37ec6f1c334d36288`, reviewed 2026-12-06.


54. Reconciled the current V36 branch head and its Actions history: confirmed branch `v36-super-intelligence` at `47d54fa71610e2cf542298c262a435eac5e557a8`; no push-triggered workflow runs exist for this ledger/audit-only head. The latest two completed V36 workflows both pass on code commit `68962c4c8c445ed263c05afb0fa8f4b0d5c9ad4d` (runs `47680591079` and `47680591054`). This distinguishes green code validation from unvalidated later ledger-only commits. Evidence: GitHub branch, Actions runs API, checked 2026-12-06.


55. Re-verified the UK market-data boundary against current official sources: FCA NSM direct programmatic access remains prohibited; FCA describes bulk API access as part of the future MIRA programme, not an available present API. LSE publishes issuer/instrument XLSX reports through its web UI, but its market-data terms require licensing for non-display/application usage; this download alone does not establish an automated-ingestion right. FCA listings data currently publishes aggregate statistics, not an issuer-level feed. No UK listing adapter was enabled. Evidence: https://data.fca.org.uk/artefacts/PUBLISHING_HUB_FAQs_v0.1.pdf; https://www.fca.org.uk/publications/newsletters/primary-market-bulletin-67; https://www.londonstockexchange.com/en/reports/issuers-and-instruments; https://www.londonstockexchange.com/en/markets-products/market-data/licensing; https://www.fca.org.uk/data/fca-listings-data (reviewed 2026-12-06).


59. Added a 10 MiB hard input bound to the provider-neutral listing-directory CSV parser before UTF-8 decoding or CSV allocation, preventing unbounded fixture/file payload processing. Evidence: commit 7e24b64aa44a1d93b54ffdb5ddc5799d8a9e40ef, `v36/listing_directory.py`.
60. Added a regression test that submits a payload one byte above the configured 10 MiB cap and asserts deterministic rejection before parsing. Evidence: commit 856f6ff12e34814868ea06c83175733f570eef4e, `tests/test_v36_listing_directory.py`.
