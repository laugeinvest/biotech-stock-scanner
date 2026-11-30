import time
from datetime import datetime
import requests
import pandas as pd
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Biotech Stock Scanner V4", page_icon="🧬", layout="wide")
st.title("🧬 Biotech Stock Scanner V4")
st.caption("V4 • Small-cap biotech discovery • SEC financial checks • dilution review • clinical-trial leads")
st.warning("Research tool only, not investment advice. Automated flags are leads, not proof of financial or clinical quality.")

# Replace this example address with a real contact email before running at scale.
SEC_HEADERS = {"User-Agent": "BiotechStockScanner/4.0 contact your-email@example.com"}
NASDAQ_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json, text/plain, */*", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}

with st.sidebar:
    st.header("Scan settings")
    mode = st.radio("Universe", ["Enter tickers", "Discover listed biotech candidates"])
    tickers_text = st.text_area("Tickers", "ICU, CRVO")
    min_cap = st.number_input("Minimum market cap (USD millions)", min_value=0, value=5, step=5)
    max_cap = st.number_input("Maximum market cap (USD millions)", min_value=1, value=1000, step=25)
    limit = st.slider("Maximum discovery candidates", 10, 150, 40, 5)
    trial_query = st.text_input("Additional trial search", "acute kidney injury OR sepsis")
    preferred_runway = st.number_input("Preferred minimum runway (months)", 0, 60, 12)
    sec_email = st.text_input("SEC contact email (required for reliable SEC access)", "your-email@example.com")
    run = st.button("🚀 Run V4 scan", type="primary", use_container_width=True)

SEC_HEADERS = {"User-Agent": f"BiotechStockScanner/4.0 contact {sec_email.strip()}"}

@st.cache_data(ttl=3600)
def sec_tickers():
    r = requests.get("https://www.sec.gov/files/company_tickers.json", headers=SEC_HEADERS, timeout=25)
    r.raise_for_status()
    return {str(v["ticker"]).upper(): str(v["cik_str"]).zfill(10) for v in r.json().values() if v.get("ticker")}

def number(v):
    try:
        s = str(v).replace("$", "").replace(",", "").strip()
        if not s or s in ("N/A", "--", "None"): return None
        mult = {"T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3}.get(s[-1:].upper(), 1)
        if mult != 1: s = s[:-1]
        return float(s) * mult
    except Exception:
        return None

@st.cache_data(ttl=1800)
def discover_biotech():
    params = {"tableonly": "true", "limit": "5000", "offset": "0", "exchange": "nasdaq,nyse"}
    r = requests.get("https://api.nasdaq.com/api/screener/stocks", params=params, headers=NASDAQ_HEADERS, timeout=35)
    r.raise_for_status()
    rows = r.json().get("data", {}).get("data", [])
    found = []
    for x in rows:
        label = " ".join(str(x.get(k, "") or "") for k in ("sector", "industry", "name")).lower()
        if x.get("symbol") and any(w in label for w in ("biotechnology", "biopharmaceutical", "biotech", "pharmaceutical")):
            found.append({"Ticker": str(x["symbol"]).upper(), "Company": x.get("name"),
                          "Sector": x.get("sector"), "Industry": x.get("industry"),
                          "Market cap USD": number(x.get("marketCap"))})
    return found

@st.cache_data(ttl=3600)
def company_facts(cik):
    r = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", headers=SEC_HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()

@st.cache_data(ttl=1800)
def submissions(cik):
    r = requests.get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=SEC_HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()

def facts_values(data, tags):
    gaap = data.get("facts", {}).get("us-gaap", {})
    for tag in tags:
        vals = []
        for unit, group in gaap.get(tag, {}).get("units", {}).items():
            vals.extend([{**v, "_tag": tag, "_unit": unit} for v in group if v.get("end") and v.get("val") is not None])
        if vals: return vals
    return []

def cash_and_date(data):
    vals = facts_values(data, ["CashAndCashEquivalentsAtCarryingValue",
                               "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"])
    vals = [v for v in vals if not v.get("start")]
    if not vals: return None, None, None
    v = sorted(vals, key=lambda x: x["end"])[-1]
    return float(v["val"]), v["end"], v["_tag"]

def quarterly_burn(data):
    vals = facts_values(data, ["NetCashProvidedByUsedInOperatingActivities",
                               "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"])
    q = []
    for v in vals:
        if not v.get("start"): continue
        try:
            days = (datetime.strptime(v["end"], "%Y-%m-%d") - datetime.strptime(v["start"], "%Y-%m-%d")).days
            if 70 <= days <= 110: q.append(v)
        except Exception: pass
    if not q: return None, None, None
    v = sorted(q, key=lambda x: x["end"])[-1]
    return max(0.0, -float(v["val"])), v["end"], v["_tag"]

def recent_sec_filings(sub, cik):
    recent = sub.get("filings", {}).get("recent", {})
    out = []
    for i, form in enumerate(recent.get("form", [])[:100]):
        if form not in ("10-K", "10-Q", "8-K", "S-1", "S-3", "424B5", "DEF 14A", "3", "4", "5"): continue
        accession = recent.get("accessionNumber", [""])[i].replace("-", "")
        doc = recent.get("primaryDocument", [""])[i]
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession}/{doc}" if accession and doc else ""
        out.append({"Form": form, "Filed": recent.get("filingDate", [""])[i],
                    "Description": recent.get("primaryDocDescription", [""])[i], "SEC link": url})
    return out

@st.cache_data(ttl=900)
def market_data(ticker):
    t = yf.Ticker(ticker)
    try: info = t.get_info()
    except Exception: info = {}
    price = None
    try:
        h = t.history(period="5d")
        if not h.empty and not h["Close"].dropna().empty: price = float(h["Close"].dropna().iloc[-1])
    except Exception: pass
    return {"Company": info.get("shortName") or info.get("longName"), "Price USD": price,
            "Market cap USD": info.get("marketCap"), "Sector": info.get("sector"), "Industry": info.get("industry")}

@st.cache_data(ttl=900)
def clinical_search(query, size=30):
    p = {"query.term": query, "pageSize": size, "format": "json", "sort": "LastUpdatePostDate:desc"}
    r = requests.get("https://clinicaltrials.gov/api/v2/studies", params=p, timeout=30)
    r.raise_for_status()
    return r.json().get("studies", [])

def trial_rows_for_company(company, ticker):
    if not company: return []
    try: studies = clinical_search(f'"{company}"', 12)
    except Exception: return []
    out = []
    for s in studies:
        p = s.get("protocolSection", {})
        ident = p.get("identificationModule", {})
        stat = p.get("statusModule", {})
        design = p.get("designModule", {})
        sponsor = p.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name", "")
        nct = ident.get("nctId", "")
        company_key = " ".join(str(company).lower().replace(",", " ").split())
        sponsor_key = " ".join(str(sponsor).lower().replace(",", " ").split())
        sponsor_match = bool(company_key and sponsor_key and
                             (company_key in sponsor_key or sponsor_key in company_key))
        out.append({"Ticker": ticker if sponsor_match else "Unverified lead",
                    "NCT ID": nct, "Title": ident.get("briefTitle"),
                    "Status": stat.get("overallStatus"),
                    "Phase": ", ".join(design.get("phases", [])) or "Not specified",
                    "Lead sponsor": sponsor,
                    "Association": "Lead sponsor name matches company" if sponsor_match
                                   else "Possible text match only — verify sponsor/affiliate",
                    "Trial link": f"https://clinicaltrials.gov/study/{nct}" if nct else ""})
    return out

def analyze(ticker, cik_map, runway_target):
    row = {"Ticker": ticker}
    try: row.update({k: v for k, v in market_data(ticker).items() if v is not None})
    except Exception as e: row["Market data note"] = str(e)[:140]
    cik = cik_map.get(ticker)
    if not cik:
        row["SEC status"] = "No SEC CIK mapping found"
        return row, [], []
    row["CIK"] = cik
    try:
        f = company_facts(cik)
        cash, cash_date, cash_tag = cash_and_date(f)
        burn, burn_date, burn_tag = quarterly_burn(f)
        row.update({"SEC cash USD": cash, "SEC cash date": cash_date, "Cash tag": cash_tag,
                    "Quarterly operating cash flow USD": None if burn is None else -burn,
                    "Cash-flow quarter end": burn_date, "Cash-flow tag": burn_tag})
        if cash is not None and burn is not None and burn > 0:
            row["Estimated runway months"] = round(cash / burn * 3, 1)
        else:
            row["Estimated runway months"] = None
            row["Runway note"] = "Not calculated: missing burn data or no burn in selected quarter"
    except Exception as e: row["SEC facts note"] = str(e)[:140]
    filings = []
    try:
        filings = recent_sec_filings(submissions(cik), cik)
        forms = [x["Form"] for x in filings[:30]]
        row["Recent SEC filings"] = ", ".join(f'{x["Form"]} {x["Filed"]}' for x in filings[:8])
        row["Registration/prospectus filing"] = any(x in forms for x in ("S-1", "S-3", "424B5"))
        row["Form 4 filed"] = "4" in forms
        alerts = []
        if row["Registration/prospectus filing"]: alerts.append("S-1/S-3/424B5: inspect offering, resale and warrant terms")
        if "8-K" in forms: alerts.append("8-K: inspect material events and financing updates")
        if row["Form 4 filed"]: alerts.append("Form 4: inspect transaction code; not proof of insider buying")
        if not alerts: alerts.append("No matching recent filing-form alert")
        row["SEC alerts"] = " | ".join(alerts)
        row["SEC status"] = "Retrieved"
    except Exception as e: row["SEC status"] = str(e)[:140]
    score, notes = 0, []
    cap = row.get("Market cap USD")
    runway = row.get("Estimated runway months")
    if cap is not None and cap <= 300_000_000: score += 2; notes.append("Small-cap")
    if runway is not None and runway >= runway_target: score += 3; notes.append("Runway meets target")
    elif runway is not None and runway < 6: score -= 3; notes.append("Short estimated runway")
    if row.get("Quarterly operating cash flow USD") is not None and row["Quarterly operating cash flow USD"] > 0:
        score += 1; notes.append("Positive operating cash flow in selected quarter")
    if row.get("Registration/prospectus filing"): score -= 1; notes.append("Recent registration/prospectus needs dilution review")
    row["Screen score"] = score
    row["Score notes"] = "; ".join(notes) if notes else "Insufficient verified inputs"
    company = row.get("Company")
    trials = trial_rows_for_company(company, ticker)
    return row, filings, trials

st.markdown("### Scope and limitations")
st.write("Discovery uses exchange screener labels. Financial checks use SEC XBRL. Clinical searches use sponsor-name text matching. "
         "This version does not parse every filing, calculate fully diluted shares, prove insider purchases or verify FDA/PDUFA dates.")

if run:
    if mode == "Enter tickers":
        tickers = list(dict.fromkeys(x.strip().upper() for x in tickers_text.replace("\\n", ",").split(",") if x.strip()))
        st.info("Universe: manually entered tickers")
    else:
        try:
            with st.spinner("Finding exchange-listed biotech/pharma candidates..."):
                discovered = discover_biotech()
            lo, hi = min_cap * 1e6, max_cap * 1e6
            eligible = [x for x in discovered if x["Market cap USD"] is not None and lo <= x["Market cap USD"] <= hi]
            eligible.sort(key=lambda x: x["Market cap USD"])
            tickers = [x["Ticker"] for x in eligible[:limit]]
            st.info(f"Found {len(discovered)} biotech/pharma-labelled candidates; scanning {len(tickers)} after market-cap filters.")
            if tickers: st.dataframe(pd.DataFrame(eligible[:limit]), use_container_width=True, hide_index=True)
        except Exception as e:
            tickers = []
            st.error(f"Discovery failed: {e}. You can still use 'Enter tickers' mode.")
    if tickers:
        try: cik_map = sec_tickers()
        except Exception as e:
            cik_map = {}
            st.error(f"SEC ticker map unavailable: {e}")
        rows, filing_rows, trial_rows = [], [], []
        bar = st.progress(0)
        status = st.empty()
        for i, ticker in enumerate(tickers):
            status.write(f"Scanning {ticker} ({i+1}/{len(tickers)})")
            try:
                row, filings, trials = analyze(ticker, cik_map, preferred_runway)
                rows.append(row)
                filing_rows.extend([{"Ticker": ticker, **f} for f in filings])
                trial_rows.extend(trials)
            except Exception as e:
                rows.append({"Ticker": ticker, "Scan error": str(e)[:180], "Screen score": 0})
            bar.progress((i+1)/len(tickers))
            time.sleep(0.12)
        status.empty(); bar.empty()
        df = pd.DataFrame(rows)
        if "Screen score" in df: df = df.sort_values("Screen score", ascending=False, na_position="last")
        st.subheader("1. Company ranking")
        st.caption("Screen score is a transparent research aid, not a return forecast. Missing data is not positive evidence.")
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.download_button("⬇️ Download company scan CSV", df.to_csv(index=False).encode("utf-8"),
                           "biotech_scan_v4.csv", "text/csv")

        st.subheader("2. SEC filings and dilution review")
        st.write("Open the filings and inspect warrants, ATM capacity, convertibles, resale shares, reverse splits and changes in shares outstanding. Filing form alone does not establish dilution.")
        st.info("V4 flags relevant SEC filing types and links to source documents. It does not yet extract every warrant term, ATM balance or fully diluted share count automatically.")
        if filing_rows:
            fdf = pd.DataFrame(filing_rows)
            st.dataframe(fdf, use_container_width=True, hide_index=True,
                         column_config={"SEC link": st.column_config.LinkColumn("Open SEC filing")})
            st.download_button("⬇️ Download SEC filings CSV", fdf.to_csv(index=False).encode("utf-8"),
                               "biotech_sec_filings_v4.csv", "text/csv")
        else: st.info("No SEC filing records returned.")

        st.subheader("3. Clinical-trial leads")
        if trial_query.strip():
            try:
                for s in clinical_search(trial_query, 30):
                    p = s.get("protocolSection", {})
                    ident = p.get("identificationModule", {})
                    stat = p.get("statusModule", {})
                    design = p.get("designModule", {})
                    sponsor = p.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name", "")
                    nct = ident.get("nctId", "")
                    trial_rows.append({"Ticker": "Unassigned search result", "NCT ID": nct,
                        "Title": ident.get("briefTitle"), "Status": stat.get("overallStatus"),
                        "Phase": ", ".join(design.get("phases", [])) or "Not specified",
                        "Lead sponsor": sponsor, "Association": "Not linked to a scanned ticker",
                        "Trial link": f"https://clinicaltrials.gov/study/{nct}" if nct else ""})
            except Exception as e: st.warning(f"Additional trial search failed: {e}")
        if trial_rows:
            tdf = pd.DataFrame(trial_rows)
            st.dataframe(tdf, use_container_width=True, hide_index=True,
                         column_config={"Trial link": st.column_config.LinkColumn("ClinicalTrials.gov")})
            st.download_button("⬇️ Download trial leads CSV", tdf.to_csv(index=False).encode("utf-8"),
                               "biotech_trials_v4.csv", "text/csv")
        else: st.info("No trial records returned. Try a broader search and verify directly on ClinicalTrials.gov.")

        st.subheader("4. Due-diligence checklist")
        for item in [
            "Check SEC cash date, restricted cash and financing after the filing date.",
            "Compare several quarters of operating cash flow; one quarter may be unusual.",
            "Read 10-K, 10-Q, 8-K, S-1/S-3 and prospectus supplements for warrants, ATM and convertibles.",
            "For Form 4, verify transaction code, price, share count and open-market purchase status.",
            "Confirm trial sponsor, phase, enrollment, primary endpoint, status and estimated completion date.",
            "Verify FDA designations, decisions and any PDUFA date in official FDA/company primary sources.",
            "Separate paid product revenue from grants, collaborations, milestones and non-binding agreements."
        ]: st.markdown(f"- [ ] {item}")
        st.subheader("5. What this version does not verify automatically")
        st.markdown("""
        - Nasdaq classifications can miss biotech companies listed under another industry.
        - Runway is a rough estimate using one recent quarterly operating cash-flow period.
        - SEC filing forms are alerts only; the app does not extract every warrant or calculate fully diluted shares.
        - A Form 4 is not necessarily a purchase; transaction codes must be reviewed.
        - Trial sponsor matches can be false positives or miss subsidiaries/former names.
        - FDA catalyst dates and PDUFA dates are not automatically verified in this version.
        """)
    else:
        st.error("No tickers selected. Enter tickers or widen the discovery market-cap range.")
else:
    st.info("Choose a universe in the sidebar and press Run V4 scan.")
    st.markdown("**Suggested first test:**")
    st.code("ICU, CRVO")
    st.markdown("**Workflow:** discover candidates → review cash/runway → inspect dilution filings → verify clinical trials → shortlist for deeper research.")
