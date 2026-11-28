from uuid import uuid4
from .risk import check_trade

def seed_state():
    return {
        "cash": 10_000.0,
        "positions": [],
        "pending": [],
        "history": [],
        "realized_pnl": 0.0,
    }

def propose_demo_trades():
    # Synthetic examples only. Prices and signals are not live market data.
    examples = [
        ("Growth Agent","DEMO-GROWTH","BUY",900,0.05,"Illustrativ small-cap setup"),
        ("Biotech Agent","DEMO-BIO","BUY",700,0.08,"Illustrativ klinisk katalysator"),
        ("Momentum Agent","DEMO-MOMO","BUY",600,0.06,"Illustrativ momentumopsætning"),
        ("Crypto Agent","BTC-DEMO","BUY",500,0.04,"Illustrativ BTC-opsætning"),
        ("Crypto Agent","ETH-DEMO","BUY",400,0.05,"Illustrativ ETH-opsætning"),
    ]
    out=[]
    for agent,symbol,side,amount,stop,reason in examples:
        out.append({
            "id": str(uuid4())[:8], "agent": agent, "symbol": symbol, "side": side,
            "notional_dkk": float(amount), "stop_pct": float(stop), "reason": reason,
            "risk_status": "PENDING", "risk_reason": ""
        })
    return out

def approve_trade(state, trade_id, cfg):
    trade = next((t for t in state["pending"] if t["id"] == trade_id), None)
    if not trade:
        return "Forslaget blev ikke fundet."
    ok, reason = check_trade(trade, state, cfg)
    if not ok:
        trade["risk_status"] = "REJECT"
        trade["risk_reason"] = reason
        return f"Afvist af risikomotor: {reason}"
    state["cash"] -= trade["notional_dkk"]
    state["positions"].append({
        "symbol": trade["symbol"], "agent": trade["agent"],
        "notional_dkk": trade["notional_dkk"], "stop_pct": trade["stop_pct"],
        "unrealized_pnl_dkk": 0.0
    })
    state["history"].append({
        "symbol": trade["symbol"], "side": "BUY (PAPER)",
        "amount_dkk": trade["notional_dkk"], "agent": trade["agent"],
        "status": "SIMULERET", "reason": trade["reason"]
    })
    state["pending"] = [t for t in state["pending"] if t["id"] != trade_id]
    return "Papirhandel gennemført."

def reject_trade(state, trade_id):
    state["pending"] = [t for t in state["pending"] if t["id"] != trade_id]

def portfolio_metrics(state):
    invested = sum(p["notional_dkk"] for p in state["positions"])
    unrealized = sum(p.get("unrealized_pnl_dkk",0) for p in state["positions"])
    equity = state["cash"] + invested + unrealized
    pnl = equity - 10_000.0 + state["realized_pnl"]
    drawdown = max(0.0, (10_000.0-equity)/10_000.0)
    return {"cash":state["cash"],"equity":equity,"pnl":pnl,"drawdown_pct":drawdown}
