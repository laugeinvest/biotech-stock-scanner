# AI Trading Desk v1 — Paper Trading Prototype

A Danish-language Streamlit dashboard for a 10,000 DKK simulated portfolio.

## Safety scope
- PAPER ONLY. No broker or exchange connection exists in this version.
- No live market data is used.
- Demo proposals are synthetic examples, not recommendations.
- No real orders can be placed.
- State is stored in the Streamlit session and resets when the session restarts.

## Run locally
Requires Python 3.11+.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Deploy to cloud
1. Create a private GitHub repository.
2. Upload the contents of this folder.
3. Create a Streamlit Community Cloud account and connect GitHub.
4. Deploy the repository with `app.py` as the entry point.
5. Keep the repository private if it contains any non-public strategy logic.
6. Do not add broker passwords, API keys, or account identifiers to the repo.

Streamlit Community Cloud is useful for a prototype. For a persistent trading service, use a private VPS/container with persistent storage, authentication, backups, and monitoring. Do not use a public dashboard for broker credentials.

## Risk rules in v1
- Starting simulated capital: 10,000 DKK
- Max risk per trade: 50 DKK
- Max combined open risk: 300 DKK
- Max position size: 25% of starting capital
- Cash reserve: 30%
- Drawdown stop: 20%
- No leverage
- BUY-only simulator

## Next engineering milestones
1. Add persistent PostgreSQL storage and authentication.
2. Add real market-data adapters (read-only).
3. Add backtesting and realistic commissions, spread, slippage, FX.
4. Add IBKR paper account integration behind an explicit paper-only configuration.
5. Add approval workflow with audit log and kill switch.
6. Add live trading only as a separate, disabled deployment requiring a deliberate review.

## Important
This prototype is not investment advice and does not establish that any strategy is profitable.
