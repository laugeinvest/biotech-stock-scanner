from dataclasses import dataclass

@dataclass
class RiskConfig:
    starting_capital_dkk: float = 10_000.0
    max_risk_per_trade_dkk: float = 50.0
    max_total_open_risk_dkk: float = 300.0
    max_drawdown_pct: float = 0.20
    max_position_pct: float = 0.25
    reserve_pct: float = 0.30

def check_trade(trade, state, cfg: RiskConfig):
    if trade["side"] != "BUY":
        return False, "Version 1 understøtter kun køb i papirhandel."
    if trade["notional_dkk"] <= 0:
        return False, "Beløbet skal være positivt."
    if trade["notional_dkk"] > cfg.starting_capital_dkk * cfg.max_position_pct:
        return False, "Positionen overstiger 25 % af startkapitalen."
    risk = trade["notional_dkk"] * trade["stop_pct"]
    if risk > cfg.max_risk_per_trade_dkk:
        return False, f"Risiko {risk:.2f} kr. overstiger grænsen på {cfg.max_risk_per_trade_dkk:.2f} kr."
    open_risk = sum(p["notional_dkk"] * p["stop_pct"] for p in state["positions"])
    if open_risk + risk > cfg.max_total_open_risk_dkk:
        return False, "Samlet åben risiko overstiger grænsen."
    metrics_equity = state["cash"] + sum(p["notional_dkk"] for p in state["positions"])
    if metrics_equity < cfg.starting_capital_dkk * (1-cfg.max_drawdown_pct):
        return False, "Drawdown-grænsen er nået. Nye handler er låst."
    if state["cash"] - trade["notional_dkk"] < cfg.starting_capital_dkk * cfg.reserve_pct:
        return False, "Handlen vil bruge den reserverede kontantbuffer."
    return True, "OK"
