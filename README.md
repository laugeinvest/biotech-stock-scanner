# Biotech Stock Scanner

Starter Streamlit dashboard for biotech stock research.

## Deploy
1. Create a public GitHub repository.
2. Upload `app.py` and `requirements.txt` to the repository root.
3. In Streamlit Community Cloud select **Deploy a public app from GitHub**.
4. Choose your repository, branch `main`, and main file `app.py`.

## Data sources
- SEC EDGAR company ticker list and XBRL Company Facts
- ClinicalTrials.gov API v2
- Yahoo Finance through yfinance

## Limitations
This is a research dashboard, not a trading system. Data may be delayed, missing, or misclassified. SEC tag extraction is intentionally basic; trial keyword search may return irrelevant studies. Verify figures and catalysts against primary filings and trial records.
