# V35 Test 3 — 100-company data-quality audit

**Run status:** completed as an audit of the available V34 artifact, not as a fresh live global scan.

## Scope
- Source artifact: `biotech_daily_scan_v34.csv` from GitHub Actions run 2026-12-04.
- Source universe: 388 rows — {'United States': 300, 'Australia ASX': 88}.
- Test sample: 100 companies — {'United States': 80, 'Australia ASX': 20}.
- Sampling: deterministic stratified sample, 80 USA and 20 Australia.

**Important limitation:** the available V34 artifact contains only USA and Australia. It does not contain Canada, Japan, Europe or UK listings, so this is not yet the originally proposed six-market global coverage test. No new live data was fetched and no GitHub files were changed.

## Results across the 100-company sample
| Check | Coverage |
|---|---:|
| Company + ticker present | 100.0% |
| SEC cash value present | 73.0% |
| Runway value present | 55.0% |
| Verified clinical phase present | 55.0% |
| ClinicalTrials query status recorded | 100.0% |
| Dilution audit status recorded | 100.0% |
| Average V33 evidence confidence | 18.2% |
| Average V33 opportunity score | 27.0 |

## By market
| market        |   sample_n |   identity_present_count |   market_present_count |   financial_cash_present_count |   runway_present_count |   clinical_phase_present_count |   clinical_query_executed_count |   dilution_audit_status_present_count |   evidence_confidence_present_count |   identity_pct |   cash_pct |   runway_pct |   clinical_phase_pct |   clinical_query_pct |   dilution_status_pct |   avg_evidence_confidence |   avg_opportunity_score |
|:--------------|-----------:|-------------------------:|-----------------------:|-------------------------------:|-----------------------:|-------------------------------:|--------------------------------:|--------------------------------------:|------------------------------------:|---------------:|-----------:|-------------:|---------------------:|---------------------:|----------------------:|--------------------------:|------------------------:|
| Australia ASX |         20 |                       20 |                     20 |                              0 |                      0 |                              0 |                              20 |                                    20 |                                  20 |            100 |        0   |          0   |                  0   |                  100 |                   100 |                       0   |                    13   |
| United States |         80 |                       80 |                     80 |                             73 |                     55 |                             55 |                              80 |                                    80 |                                  80 |            100 |       91.2 |         68.8 |                 68.8 |                  100 |                   100 |                      22.7 |                    30.5 |

## Interpretation
- The artifact supplies a usable 100-company starting sample and extensive existing analytical columns.
- Cash and runway fields are not complete for every company; missing values must remain unknown, not zero.
- The presence of a dilution audit status does not mean the cap table is fully reconciled. The source labels much of this as partial extraction only.
- Clinical query status is recorded, but a recorded query is not proof that all company trials were found or correctly attributed.
- Evidence confidence and opportunity scores are V33 outputs, not independently validated V35 scores.

## Next required work
1. Build/import a verified global universe that adds Canada, Japan, Europe and UK.
2. Add market-specific filing adapters before claiming global financial coverage.
3. Re-run the same 100-company audit using source documents retrieved during the run.
4. Compare extracted cash, burn, runway and dilution against original filings.
