import re
import time
import requests
import pandas as pd
import streamlit as st
import yfinance as yf

# Biotech Stock Scanner V2
# Research tool only. Verify all figures against primary filings.

st.set_page_config(page_title="Biotech Stock Scanner V2", page_icon="🧬", layout="wide")
st.title("🧬 Biotech Stock Scanner V2")
st.caption("Automatic US biotech discovery • SEC financial checks • clinical-trial search")
st.warning(
    "Research tool only — not investment advice. Market data may be delayed or incomplete. "
    "Automated flags are screening signals, not proof of financial or clinical quality."
)

NASDAQ_API = "https://api.nasdaq.com/api/screener/stocks"
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{}.json"
TRIALS_API = "https://clinicaltrials.gov/api/v2/studies"

BIOTECH_TERMS = (
    "biotech", "biotechnology", "therapeutic", "therapeutics", "bioscience",
    "biopharma", "pharmaceutical", "pharmaceuticals", "biological products",
    "genomics", "gene therapy", "cell therapy", "immunotherapy", "oncology",
    "drug discovery", "life sciences"
)

def headers(sec_email=""):
    contact = sec_email.strip() or "research@example.com"
    return {
        "User-Agent": f"BiotechStockScanner/2.0 contact {contact}",
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://www.nasdaq.com",
        "Referer": "https://www.nasdaq.com/",
    }

def parse_market_cap(value):
    """Convert Nasdaq strings such as '$1.25B' or '$450.2M' to USD."""
    if value is None:
        return None
    s = str(value).replace("$", "").replace(",", "").strip().upper()
    if not s or s in {"N/A", "NA", "NAN", "-"}:
        return None
    try:
        multiplier = 1
        if s.endswith("T"):
            multiplier, s = 1e12, s[:-1]
        elif s.endswith("B"):
            multiplier, s = 1e9, s[:-1]
        elif s.endswith("M"):
            multiplier, s = 1e6, s[:-1]
        elif s.endswith("K"):
            multiplier, s = 1e3, s[:-1]
        return float(s) * multiplier
    except (TypeError, ValueError):
        return None

@st.cache_data(ttl=6 * 3600, show_spinner=False)
def sec_ticker_map(sec_email):
    r = requests.get(SEC_TICKERS_URL, headers=headers(sec_email), timeout=25)
    r.raise_for_status()
    return {
        str(v["ticker"]).upper(): str(v["cik_str"]).zfill(10)
        for v in r.json().values()
        if v.get("ticker")
    }

@st.cache_data(ttl=6 * 3600, show_spinner=False)
def discover_biotech(sec_email, exchanges):
    """Discover likely biotech/pharma issuers from Nasdaq's public screener."""
    found = []
    for exchange in exchanges:
        params = {"tableonly": "true", "limit": "5000", "exchange": exchange}
        r = requests.get(NASDAQ_API, params=params, headers=headers(sec_email), timeout=30)
        r.raise_for_status()
        payload = r.json()
        rows = (payload.get("data") or {}).get("table", {}).get("rows") or []
        for item in rows:
            symbol = str(item.get("symbol", "")).strip().upper()
            name = str(item.get("name", "") or "")
            sector = str(item.get("sector", "") or "")
            industry = str(item.get("industry", "") or "")
            searchable = f"{name} {sector} {industry}".lower()
            if not symbol or not any(term in searchable for term in BIOTECH_TERMS):
                continue
            market_cap = parse_market_cap(item.get("marketCap"))
            found.append({
                "Ticker": symbol,
                "Company": name,
                "Exchange": exchange.upper(),
                "Sector": sector,
                "Industry": industry,
                "Market cap USD": market_cap,
                "Nasdaq price": item.get("lastsale"),
            })
        time.sleep(0.25)
    if not found:
        return pd.DataFrame()
    df = pd.DataFrame(found).drop_duplicates(subset=["Ticker"])
    return df.sort_values("Market cap USD", ascending=True, na_position="last")

@st.cache_data(ttl=3600, show_spinner=False)
def sec_company_facts(cik, sec_email):
    r = requests.get(SEC_FACTS_URL.format(cik), headers=headers(sec_email), timeout=30)
    r.raise_for_status()
    return r.json()

def fact_values(facts, tags):
    gaap = facts.get("facts", {}).get("us-gaap", {})
    for tag in tags:
        item = gaap.get(tag, {})
        units = item.get("units", {})
        entries = units.get("USD", [])
        if entries:
            return entries
    return []

def latest_instant_value(facts, tags):
    candidates = []
    for tag in tags:
        item = facts.get("facts", {}).get("us-gaap", {}).get(tag, {})
        for unit_rows in item.get("units", {}).values():
            for row in unit_rows:
                if row.get("end") and not row.get("start"):
                    candidates.append(row)
    if not candidates:
        return None, None
    candidates.sort(key=lambda x: x.get("end", ""))
    latest = candidates[-1]
    return latest.get("val"), latest.get("end")

def latest_quarterly_operating_cash_flow(facts):
    tags = [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ]
    candidates = []
    for tag in tags:
        item = facts.get("facts", {}).get("us-gaap", {}).get(tag, {})
        for row in item.get("units", {}).get("USD", []):
            if row.get("form") not in {"10-Q", "10-K"}:
                continue
            if not row.get("start") or not row.get("end"):
                continue
            try:
                days = (pd.Timestamp(row["end"]) - pd.Timestamp(row["start"])).days
            except Exception:
                continue
            # Prefer discrete quarter-length periods; exclude YTD and annual totals.
            if 70 <= days <= 110:
                candidates.append(row)
    if not candidates:
        return None, None
    candidates.sort(key=lambda x: x.get("end", ""))
    latest = candidates[-1]
    return latest.get("val"), latest.get("end")

def filing_review_link(cik):
    if not cik:
        return ""
    return f"https://www.sec.gov/edgar/browse/?CIK={int(cik)}&owner=exclude"

def score_company(row):
    """A transparent preliminary screen. Missing data never earns a positive score."""
    score = 0
    reasons = []
    runway = row.get("Cash runway months")
    if pd.notna(runway):
        if runway >= 24:
            score += 25
            reasons.append("24+ months cash runway")
        elif runway >= 12:
            score += 17
            reasons.append("12–24 months cash runway")
        elif runway >= 6:
            score += 7
            reasons.append("6–12 months cash runway")
        else:
            reasons.append("under 6 months cash runway")
    else:
        reasons.append("cash runway unavailable")

    market_cap = row.get("Market cap USD")
    if pd.notna(market_cap):
        if 50e6 <= market_cap <= 1e9:
            score += 15
            reasons.append("within small-cap target range")
        elif market_cap < 50e6:
            score += 8
            reasons.append("micro-cap: higher risk")
        elif market_cap <= 2e9:
            score += 8
            reasons.append("mid-cap range")
    else:
        reasons.append("market cap unavailable")

    cash = row.get("SEC cash USD")
    if pd.notna(cash) and cash > 0:
        score += 10
        reasons.append("SEC cash balance reported")

    # These are deliberately not guessed from company names.
    score += 0
    reasons.append("warrants/ATM require filing review")
    reasons.append("clinical phase and catalyst require trial verification")
    return score * 2, "; ".join(reasons)

def analyze_ticker(ticker, name, market_cap, cik, sec_email):
    row = {
        "Ticker": ticker,
        "Company": name,
        "Market cap USD": market_cap,
        "CIK": cik or "",
        "Price USD": None,
        "SEC cash USD": None,
        "SEC cash date": None,
        "Quarterly operating cash flow USD": None,
        "Cash runway months": None,
        "SEC filing review": filing_review_link(cik),
        "Data notes": "",
    }
    try:
        yt = yf.Ticker(ticker)
        info = yt.get_info()
        hist = yt.history(period="5d", auto_adjust=False)
        if info.get("shortName") or info.get("longName"):
            row["Company"] = info.get("shortName") or info.get("longName")
        if not hist.empty and not hist["Close"].dropna().empty:
            row["Price USD"] = float(hist["Close"].dropna().iloc[-1])
        if not row["Market cap USD"]:
            row["Market cap USD"] = info.get("marketCap")
    except Exception as e:
        row["Data notes"] += f"Yahoo data: {str(e)[:100]}. "

    if cik:
        try:
            facts = sec_company_facts(cik, sec_email)
            cash, cash_date = latest_instant_value(
                facts,
                [
                    "CashAndCashEquivalentsAtCarryingValue",
                    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
                ],
            )
            ocf, ocf_date = latest_quarterly_operating_cash_flow(facts)
            row["SEC cash USD"] = cash
            row["SEC cash date"] = cash_date
            row["Quarterly operating cash flow USD"] = ocf
            if cash is not None and ocf is not None and ocf < 0:
                row["Cash runway months"] = round((cash / abs(ocf)) * 3, 1)
            elif ocf is not None and ocf >= 0:
                row["Cash runway months"] = None
                row["Data notes"] += "Latest reported quarter had positive operating cash flow; runway not calculated. "
        except Exception as e:
            row["Data notes"] += f"SEC facts: {str(e)[:100]}. "
    else:
        row["Data notes"] += "No SEC CIK match; SEC cash/runway unavailable. "

    score, rationale = score_company(row)
    row["Preliminary score / 100"] = score
    row["Score explanation"] = rationale
    return row

@st.cache_data(ttl=900, show_spinner=False)
def search_clinical_trials(query, page_size=30):
    params = {
        "query.term": query,
        "pageSize": page_size,
        "format": "json",
        "sort": "LastUpdatePostDate:desc",
    }
    r = requests.get(TRIALS_API, params=params, timeout=30)
    r.raise_for_status()
    return r.json().get("studies", [])

with st.sidebar:
    st.header("Discovery settings")
    sec_email = st.text_input("SEC contact email", placeholder="your-email@example.com")
    exchanges = st.multiselect(
        "Exchanges",
        ["nasdaq", "nyse", "amex"],
        default=["nasdaq", "nyse", "amex"],
        help="OTC securities are excluded.",
    )
    min_cap = st.number_input("Minimum market cap (USD)", min_value=0, value=20_000_000, step=10_000_000)
    max_cap = st.number_input("Maximum market cap (USD)", min_value=20_000_000, value=2_000_000_000, step=50_000_000)
    candidate_limit = st.slider("Maximum companies to analyze", 10, 50, 30, 5)
    st.divider()
    st.header("Manual scan")
    manual_tickers = st.text_area("Optional tickers, comma separated", "ICU, CRVO")
    st.divider()
    st.header("Clinical trials")
    trial_query = st.text_input("Clinical trial search", "acute kidney injury OR sepsis")
    run_discovery = st.button("🔎 Discover biotech stocks", type="primary", use_container_width=True)
    run_manual = st.button("Run manual ticker scan", use_container_width=True)
    run_trials = st.button("Search clinical trials", use_container_width=True)

st.info(
    "Discovery uses exchange screener classifications and company descriptions. "
    "It can miss biotech companies classified under other industries and may include false positives."
)

if run_discovery:
    if not exchanges:
        st.error("Choose at least one exchange.")
    else:
        try:
            with st.spinner("Finding biotech/pharma candidates from exchange listings..."):
                universe = discover_biotech(sec_email, tuple(exchanges))
            if universe.empty:
                st.warning("No candidates returned. The exchange screener may have changed or be temporarily unavailable.")
            else:
                universe = universe[
                    universe["Market cap USD"].notna()
                    & (universe["Market cap USD"] >= min_cap)
                    & (universe["Market cap USD"] <= max_cap)
                ].copy()
                universe = universe.head(candidate_limit)
                st.subheader(f"Discovered candidates ({len(universe)})")
                st.dataframe(universe, use_container_width=True, hide_index=True)
                mapping = sec_ticker_map(sec_email)
                analyzed = []
                progress = st.progress(0)
                status = st.empty()
                for i, item in enumerate(universe.to_dict("records"), start=1):
                    ticker = item["Ticker"]
                    status.write(f"Analyzing {ticker} ({i}/{len(universe)})...")
                    analyzed.append(
                        analyze_ticker(
                            ticker,
                            item.get("Company", ""),
                            item.get("Market cap USD"),
                            mapping.get(ticker),
                            sec_email,
                        )
                    )
                    progress.progress(i / len(universe))
                    time.sleep(0.15)
                status.empty()
                result = pd.DataFrame(analyzed).sort_values(
                    "Preliminary score / 100", ascending=False
                )
                st.subheader("Preliminary ranking")
                st.dataframe(
                    result,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "SEC filing review": st.column_config.LinkColumn("SEC filings"),
                        "Market cap USD": st.column_config.NumberColumn(format="$%.0f"),
                        "SEC cash USD": st.column_config.NumberColumn(format="$%.0f"),
                        "Quarterly operating cash flow USD": st.column_config.NumberColumn(format="$%.0f"),
                        "Price USD": st.column_config.NumberColumn(format="$%.4f"),
                    },
                )
                st.download_button(
                    "Download ranking as CSV",
                    result.to_csv(index=False).encode("utf-8"),
                    file_name="biotech_scanner_ranking.csv",
                    mime="text/csv",
                )
                st.caption(
                    "Score is a preliminary data-availability/cash screen only. "
                    "It does not score clinical efficacy, FDA probability, warrants, ATM capacity, or insider activity."
                )
        except Exception as e:
            st.error(f"Discovery failed: {e}")

if run_manual:
    tickers = list(dict.fromkeys(
        x.strip().upper()
        for x in manual_tickers.replace("\n", ",").split(",")
        if x.strip()
    ))
    if not tickers:
        st.warning("Enter at least one ticker.")
    else:
        try:
            mapping = sec_ticker_map(sec_email)
        except Exception as e:
            mapping = {}
            st.warning(f"SEC ticker list unavailable: {e}")
        rows = []
        progress = st.progress(0)
        for i, ticker in enumerate(tickers, start=1):
            rows.append(analyze_ticker(ticker, "", None, mapping.get(ticker), sec_email))
            progress.progress(i / len(tickers))
        result = pd.DataFrame(rows)
        st.subheader("Manual company scan")
        st.dataframe(result, use_container_width=True, hide_index=True)
        st.download_button(
            "Download manual scan as CSV",
            result.to_csv(index=False).encode("utf-8"),
            file_name="biotech_manual_scan.csv",
            mime="text/csv",
        )

if run_trials:
    try:
        with st.spinner("Searching ClinicalTrials.gov..."):
            studies = search_clinical_trials(trial_query)
        trials = []
        for study in studies:
            p = study.get("protocolSection", {})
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
                "Last update": status.get("studyFirstPostDateStruct", {}).get("date"),
                "Trial link": f"https://clinicaltrials.gov/study/{nct}" if nct else "",
            })
        st.subheader(f"Clinical trials found ({len(trials)})")
        st.dataframe(
            pd.DataFrame(trials),
            use_container_width=True,
            hide_index=True,
            column_config={"Trial link": st.column_config.LinkColumn("Trial link")},
        )
    except Exception as e:
        st.error(f"ClinicalTrials.gov request failed: {e}")

st.divider()
st.subheader("What this version does not yet verify automatically")
st.markdown(
    """
    - **Warrants / ATM / convertibles:** open the linked SEC filings and inspect the latest 10-K, 10-Q and 8-K.
    - **Insider buying:** not yet extracted from Forms 3, 4 and 5.
    - **FDA catalysts:** not yet matched to official FDA calendars or company announcements.
    - **Clinical phase per company:** trial search is a separate query and does not prove that a trial belongs to a ticker.
    - **Cash runway:** uses the latest reported SEC cash balance and a recent discrete quarterly operating cash-flow figure when available; restricted cash, financing after the filing date and unusual one-off costs may affect the result.
    """
)
