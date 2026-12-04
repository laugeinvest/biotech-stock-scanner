# V36 Global Biotech Intelligence Engine

V36 is developed on its own branch and does not replace V35 or the protected main/V34 line.

## Current implemented modules
- Conservative global sector classification: direct product/pipeline evidence is distinguished from indirect industry signals and adjacent medtech.
- ClinicalTrials.gov sponsor-to-issuer candidate linking: normalized legal names and explicitly supplied aliases create review-required candidates only. Ambiguous names, missing sponsors and invalid source records are not silently assigned.
- No ticker-based issuer identity or fuzzy trial ownership matching.

## Validation
Run:
```bash
python -m unittest discover -s v36/tests -v
python -m unittest discover -s v35/tests -v
```

## Important limitations
Sponsor-name matching does not prove that a trial belongs to a listed parent company. Subsidiary relationships, licensing, co-development and asset ownership require separate documentary evidence. The V36 modules are not yet a production global scanner or a complete issuer universe.
