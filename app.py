import streamlit as st
import pandas as pd
from datetime import datetime, timezone
from trading_desk.engine import seed_state, propose_demo_trades, approve_trade, reject_trade, portfolio_metrics
from trading_desk.risk import RiskConfig

st.set_page_config(page_title="AI Trading Desk v1", page_icon="🤖", layout="wide")
st.title("🤖 AI Trading Desk")
st.caption("Version 1.0 · Simuleret handel · Ingen forbindelse til rigtige konti eller live-ordrer")

if "desk" not in st.session_state:
    st.session_state.desk = seed_state()

state = st.session_state.desk
cfg = RiskConfig()

with st.sidebar:
    st.header("Kontrolpanel")
    st.metric("Startkapital", "10.000 DKK")
    st.metric("Handelstilstand", "PAPER ONLY")
    st.warning("Livehandel er deaktiveret i denne version.")
    st.divider()
    st.subheader("Risikoregler")
    st.write(f"Maks. risiko pr. handel: **{cfg.max_risk_per_trade_dkk:,.0f} kr.**")
    st.write(f"Maks. samlet åben risiko: **{cfg.max_total_open_risk_dkk:,.0f} kr.**")
    st.write(f"Stop ved samlet drawdown: **{cfg.max_drawdown_pct:.0%}**")
    st.write("Gearing: **Deaktiveret**")

metrics = portfolio_metrics(state)
c1,c2,c3,c4 = st.columns(4)
c1.metric("Porteføljeværdi", f"{metrics['equity']:,.2f} kr.", f"{metrics['pnl']:+,.2f} kr.")
c2.metric("Kontanter", f"{metrics['cash']:,.2f} kr.")
c3.metric("Åbne positioner", str(len(state["positions"])))
c4.metric("Realiseret P/L", f"{state['realized_pnl']:+,.2f} kr.")

tab1, tab2, tab3, tab4 = st.tabs(["Oversigt", "Agenter", "Godkendelseskø", "Handelshistorik"])
with tab1:
    st.subheader("Portefølje")
    if state["positions"]:
        st.dataframe(pd.DataFrame(state["positions"]), use_container_width=True, hide_index=True)
    else:
        st.info("Ingen åbne positioner endnu. Generér demo-forslag under fanen Agenter.")
    st.subheader("Risikostatus")
    st.success("Risikomotor aktiv · Alle ordrer simuleres lokalt.")
    if metrics["drawdown_pct"] >= cfg.max_drawdown_pct:
        st.error("Drawdown-grænsen er nået. Nye handler skal stoppes.")
    else:
        st.write(f"Nuværende drawdown: {metrics['drawdown_pct']:.2%}")

with tab2:
    st.subheader("Specialiserede agenter")
    agents = [
        ("Growth Agent","Amerikanske small-cap vækstaktier","Scanning / demo"),
        ("Biotech Agent","Kliniske studier, FDA, cash runway og udvanding","Scanning / demo"),
        ("Momentum Agent","Pris- og volumenmomentum","Scanning / demo"),
        ("Crypto Agent","BTC og ETH","Scanning / demo"),
        ("Research Agent","Uafhængig kontrol af teser og risici","Kontrol / demo"),
    ]
    for name, desc, status in agents:
        with st.expander(name, expanded=False):
            st.write(desc)
            st.caption(status)
    st.warning("Agenternes forslag nedenfor er demonstrationsdata – ikke aktuelle markedssignaler eller investeringsanbefalinger.")
    if st.button("Generér demonstrationsforslag", type="primary"):
        state["pending"] = propose_demo_trades()
        st.rerun()
    if state["pending"]:
        st.dataframe(pd.DataFrame(state["pending"]), use_container_width=True, hide_index=True)

with tab3:
    st.subheader("Handler der afventer godkendelse")
    if not state["pending"]:
        st.info("Ingen forslag afventer.")
    else:
        for trade in list(state["pending"]):
            with st.container(border=True):
                a,b,c = st.columns([3,2,2])
                a.markdown(f"**{trade['symbol']} · {trade['side']}**")
                a.caption(f"{trade['agent']} · {trade['reason']}")
                b.write(f"Beløb: **{trade['notional_dkk']:,.0f} kr.**")
                c.write(f"Stopafstand: **{trade['stop_pct']:.1%}**")
                if trade.get("risk_status") == "REJECT":
                    st.error(f"Risikomotor afviser: {trade['risk_reason']}")
                else:
                    st.info("Klar til manuel godkendelse i simulatoren.")
                x,y = st.columns(2)
                if x.button("Godkend papirhandel", key=f"approve_{trade['id']}", disabled=trade.get("risk_status")=="REJECT"):
                    msg = approve_trade(state, trade["id"], cfg)
                    st.toast(msg)
                    st.rerun()
                if y.button("Afvis", key=f"reject_{trade['id']}"):
                    reject_trade(state, trade["id"])
                    st.rerun()

with tab4:
    st.subheader("Handelshistorik")
    if state["history"]:
        st.dataframe(pd.DataFrame(state["history"]), use_container_width=True, hide_index=True)
    else:
        st.info("Ingen handler gennemført endnu.")

st.divider()
st.caption(f"Senest vist: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} · Data gemmes kun i Streamlit-sessionen i denne prototype.")
