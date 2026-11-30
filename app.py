import streamlit as st
import pandas as pd
import requests
import yfinance as yf

st.set_page_config(page_title="Biotech Stock Scanner", page_icon="🧬", layout="wide")
st.title("🧬 Biotech Stock Scanner")
st.caption("Small-cap biotech research dashboard")
st.warning("Research tool only, not investment advice. Data can be delayed or incomplete; verify against primary sources.")

with st.sidebar:
    tickers_input = st.text_area("Tickers, separated by commas", "ICU, CRVO")
    trial_query = st.text_input("Clinical trial search", "acute kidney injury OR sepsis")
    run = st.button("Run scan", type="primary")

@st.cache_data(ttl=3600)
def sec_tickers():
    h = {"User-Agent": "BiotechScanner contact research@example.com"}
    r = requests.get("https://www.sec.gov/files/company_tickers.json", headers=h, timeout=20)
    r.raise_for_status()
    return {v["ticker"].upper(): str(v["cik_str"]).zfill(10) for v in r.json().values()}

@st.cache_data(ttl=3600)
def sec_facts(cik):
    h = {"User-Agent": "BiotechScanner contact research@example.com"}
    u = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    r = requests.get(u, headers=h, timeout=20)
    r.raise_for_status()
    return r.json()

@st.cache_data(ttl=900)
def clinical_trials(query):
    u = "https://clinicaltrials.gov/api/v2/studies"
    p = {"query.term": query, "pageSize": 30, "format": "json", "sort": "LastUpdatePostDate:desc"}
    r = requests.get(u, params=p, timeout=30)
    r.raise_for_status()
    return r.json().get("studies", [])

def latest_us_gaap(facts, tags):
    gaap = facts.get("facts", {}).get("us-gaap", {})
    for tag in tags:
        item = gaap.get(tag, {})
        vals = [v for group in item.get("units", {}).values() for v in group]
        if vals:
            vals.sort(key=lambda x: x.get("end", ""))
            return vals[-1].get("val"), vals[-1].get("end")
    return None, None

if run:
    tickers = list(dict.fromkeys(x.strip().upper() for x in tickers_input.replace("\n", ",").split(",") if x.strip()))
    rows = []
    try:
        mapping = sec_tickers()
    except Exception as e:
        mapping = {}
        st.error(f"Could not load SEC ticker list: {e}")

    with st.spinner("Loading company data..."):
        for ticker in tickers:
            row = {"Ticker": ticker}
            try:
                info = yf.Ticker(ticker).get_info()
                hist = yf.Ticker(ticker).history(period="5d")
                row["Company"] = info.get("shortName") or info.get("longName")
                row["Price USD"] = float(hist["Close"].dropna().iloc[-1]) if not hist.empty else None
                row["Market cap USD"] = info.get("marketCap")
                row["Cash (Yahoo) USD"] = info.get("totalCash")
            except Exception as e:
                row["Market data note"] = str(e)[:120]
            cik = mapping.get(ticker)
            if cik:
                try:
                    facts = sec_facts(cik)
                    cash, cash_date = latest_us_gaap(facts, ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"])
                    row["SEC cash USD"] = cash
                    row["SEC cash date"] = cash_date
                    row["CIK"] = cik
                except Exception as e:
                    row["SEC note"] = str(e)[:120]
            else:
                row["SEC note"] = "Ticker not found in SEC list"
            rows.append(row)

    st.subheader("Company overview")
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.subheader("Clinical trials")
    try:
        studies = clinical_trials(trial_query)
        trials = []
        for s in studies:
            p = s.get("protocolSection", {})
            ident = p.get("identificationModule", {})
            status = p.get("statusModule", {})
            design = p.get("designModule", {})
            sponsor = p.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {})
            nct = ident.get("nctId", "")
            trials.append({
                "NCT ID": nct,
                "Title": ident.get("briefTitle"),
                "Status": status.get("overallStatus"),
                "Phase": ", ".join(design.get("phases", [])),
                "Sponsor": sponsor.get("name"),
                "Link": f"https://clinicaltrials.gov/study/{nct}" if nct else ""
            })
        st.dataframe(pd.DataFrame(trials), use_container_width=True, hide_index=True,
                     column_config={"Link": st.column_config.LinkColumn("Trial link")})
    except Exception as e:
        st.error(f"ClinicalTrials.gov request failed: {e}")

    st.subheader("Due-diligence checklist")
    st.markdown("""
    - Cash runway: compare cash with quarterly operating cash burn.
    - Dilution: inspect warrants, ATM facilities, convertibles and share-count changes.
    - Clinical risk: verify phase, enrollment, endpoints and readout timing.
    - Regulatory risk: verify FDA designations and decisions in primary sources.
    - Commercial proof: separate paid revenue from partnerships and non-binding agreements.
    """)
else:
    st.info("Enter tickers in the sidebar and press Run scan.")
    st.markdown("### Planned next features")
    st.markdown("- Warrant and dilution extraction from SEC filings\n- Cash runway calculations\n- FDA catalyst calendar\n- Transparent scoring and ranking")
