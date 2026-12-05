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

## Critical limitations
- The baseline formula is a transparent heuristic, not a trained AI model or validated return predictor.
- Forecast probabilities are not calibrated until evaluated on a sufficiently large point-in-time dataset.
- Outcome prices must be adjusted consistently for splits and distributions upstream.
- This slice does not yet ingest live market data, clinical evidence, filings or catalysts. V35 remains the source-adapter foundation.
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
- Stable filer identity uses the EDINET code where available; a validated Japanese corporate number is only a fallback.
- EDINET filers are not assumed to be listed or biotech. Exchange/security matching and biotech classification remain separate verification steps.
- This is a payload normalizer, not a scheduled API crawler or an automatic EDINET API-key setup.
