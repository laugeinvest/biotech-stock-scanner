import re
import time
from datetime import date, datetime
from difflib import SequenceMatcher

import pandas as pd
import requests
import streamlit as st
import yfinance as yf

# ============================================================
# BIOTECH STOCK SCANNER V6 — transparent 100-point research score
# ============================================================

st.set_page_config(page_title="Biotech Stock Scanner V6", page_icon="🧬", layout="wide")
st.title("🧬 Biotech Stock Scanner V6")
st.caption(
    "Small-cap discovery • clinical pipeline • cash runway • SEC dilution alerts "
    "• catalyst timing • transparent 0–100 research score"
)
st.warning(
    "Research tool only — not investment advice. A high score is not a price target "
    "or a guarantee of returns. Verify source documents before investing."
)

NASDAQ_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.nasdaq.com",
    "Referer": "https://www.nasdaq.com/",
}
CTG_BASE = "https://clinicaltrials.gov/api/v2/studies"


# --------------------------- helpers ---------------------------

def clean_ticker(value):
    return str(value or "").strip().upper().replace("$", "")


def normalize_name(value):
    value = str(value or "").lower()
    value = re.sub(
        r"\b(incorporated|inc|corporation|corp|company|co|limited|ltd|plc|llc|holdings|holding)\b",
        " ", value
    )
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def number(value):
    try:
        s = str(value).replace("$", "").replace(",", "").strip()
        if not s or s.upper() in {"N/A", "--", "NONE", "NAN"}:
            return None
        multiplier = {"T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3}.get(s[-1:].upper(), 1)
        if multiplier != 1:
            s = s[:-1]
        return float(s) * multiplier
    except Exception:
        return None


def safe_date(value):
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def parse_aliases(raw_text):
    aliases = {}
    for line in raw_text.splitlines():
        if ":" not in line:
            continue
        ticker, names = line.split(":", 1)
        ticker = clean_ticker(ticker)
        if ticker:
            aliases[ticker] = [x.strip() for x in names.split(";") if x.strip()]
    return aliases


def fmt_money(value):
    if value is None or pd.isna(value):
        return "N/A"
    value = float(value)
    sign = "-" if value < 0 else ""
    value = abs(value)
    if value >= 1e9:
        return f"{sign}${value / 1e9:.2f}B"
    if value >= 1e6:
        return f"{sign}${value / 1e6:.1f}M"
    return f"{sign}${value:,.0f}"


# --------------------------- sidebar ---------------------------

with st.sidebar:
    st.header("Scan settings")
    mode = st.radio("Universe", ["Enter tickers", "Discover listed biotech candidates"])
    tickers_text = st.text_area("Tickers", "ICU, CRVO", help="Comma- or line-separated ticker symbols.")
    aliases_text = st.text_area(
        "Company / trial-sponsor aliases",
        "ICU: SeaStar Medical; SeaStar Medical Holding\nCRVO: CervoMed; Diffusion Pharmaceuticals",
        help="One company per line: TICKER: alias 1; alias 2. Check these manually.",
    )
    min_cap = st.number_input("Minimum market cap (USD millions)", min_value=0, value=5, step=5)
    max_cap = st.number_input("Maximum market cap (USD millions)", min_value=1, value=1000, step=25)
    limit = st.slider("Maximum discovery candidates", 10, 150, 40, 5)
    preferred_runway = st.number_input("Preferred runway (months)", 0, 60, 12)
    trial_query = st.text_input("General clinical-trial search", "acute kidney injury OR sepsis")
    sec_email = st.text_input("SEC contact email", "", placeholder="name@example.com")
    dilution_assessment = st.selectbox(
        "Manual dilution review",
        [
            "Not reviewed — keep score conservative",
            "Reviewed: low dilution risk",
            "Reviewed: moderate dilution risk",
            "Reviewed: high dilution risk",
        ],
        help="Only select a reviewed option after checking warrants, ATM, convertibles and resale registrations in SEC documents."
    )
    run = st.button("🚀 Run V6 scan", type="primary", use_container_width=True)

if not sec_email.strip() or "@" not in sec_email or "." not in sec_email.split("@")[-1]:
    st.info("Enter a valid contact email in the sidebar before scanning. SEC requests require an identifying User-Agent.")
    st.stop()

SEC_HEADERS = {"User-Agent": f"BiotechStockScanner/6.0 {sec_email.strip()}"}
ALIASES = parse_aliases(aliases_text)


# --------------------------- data sources ---------------------------

@st.cache_data(ttl=3600, show_spinner=False)
def sec_tickers():
    response = requests.get(
        "https://www.sec.gov/files/company_tickers.json",
        headers=SEC_HEADERS, timeout=25
    )
    response.raise_for_status()
    return {
        clean_ticker(item["ticker"]): str(item["cik_str"]).zfill(10)
        for item in response.json().values() if item.get("ticker")
    }


@st.cache_data(ttl=1800, show_spinner=False)
def discover_biotech():
    params = {"tableonly": "true", "limit": "5000", "offset": "0", "exchange": "nasdaq,nyse"}
    response = requests.get(
        "https://api.nasdaq.com/api/screener/stocks",
        params=params, headers=NASDAQ_HEADERS, timeout=35
    )
    response.raise_for_status()
    rows = response.json().get("data", {}).get("data", []) or []
    output = []
    for item in rows:
        label = " ".join(
            str(item.get(k, "") or "") for k in ("sector", "industry", "name")
        ).lower()
        if item.get("symbol") and any(
            term in label for term in ("biotechnology", "biopharmaceutical", "biotech", "pharmaceutical")
        ):
            output.append({
                "Ticker": clean_ticker(item.get("symbol")),
                "Company": item.get("name"),
                "Sector": item.get("sector"),
                "Industry": item.get("industry"),
                "Market cap USD": number(item.get("marketCap")),
            })
    return output


@st.cache_data(ttl=3600, show_spinner=False)
def company_facts(cik):
    response = requests.get(
        f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
        headers=SEC_HEADERS, timeout=30
    )
    response.raise_for_status()
    return response.json()


@st.cache_data(ttl=1800, show_spinner=False)
def submissions(cik):
    response = requests.get(
        f"https://data.sec.gov/submissions/CIK{cik}.json",
        headers=SEC_HEADERS, timeout=30
    )
    response.raise_for_status()
    return response.json()


@st.cache_data(ttl=900, show_spinner=False)
def market_data(ticker):
    instrument = yf.Ticker(ticker)
    try:
        info = instrument.get_info()
    except Exception:
        info = {}
    price = None
    try:
        history = instrument.history(period="5d")
        closes = history["Close"].dropna() if not history.empty else pd.Series(dtype=float)
        if not closes.empty:
            price = float(closes.iloc[-1])
    except Exception:
        pass
    return {
        "Company": info.get("shortName") or info.get("longName"),
        "Price USD": price,
        "Market cap USD": info.get("marketCap"),
        "Sector": info.get("sector"),
        "Industry": info.get("industry"),
        "Shares outstanding": info.get("sharesOutstanding"),
        "Enterprise value USD": info.get("enterpriseValue"),
        "52-week change": info.get("52WeekChange"),
    }


@st.cache_data(ttl=900, show_spinner=False)
def clinical_search(query, size=40):
    params = {
        "query.term": query,
        "pageSize": size,
        "format": "json",
        "sort": "LastUpdatePostDate:desc",
    }
    response = requests.get(CTG_BASE, params=params, timeout=30)
    response.raise_for_status()
    return response.json().get("studies", [])


# --------------------------- SEC extraction ---------------------------

def facts_values(data, tags):
    gaap = data.get("facts", {}).get("us-gaap", {})
    for tag in tags:
        values = []
        for unit, group in gaap.get(tag, {}).get("units", {}).items():
            values.extend([
                {**item, "_tag": tag, "_unit": unit}
                for item in group
                if item.get("end") and item.get("val") is not None
            ])
        if values:
            return values
    return []


def cash_and_date(data):
    values = facts_values(data, [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ])
    values = [item for item in values if not item.get("start")]
    if not values:
        return None, None
    item = sorted(values, key=lambda x: x["end"])[-1]
    return float(item["val"]), item["end"]


def quarterly_burn(data):
    values = facts_values(data, [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ])
    quarterly = []
    for item in values:
        if not item.get("start"):
            continue
        try:
            days = (
                datetime.strptime(item["end"], "%Y-%m-%d")
                - datetime.strptime(item["start"], "%Y-%m-%d")
            ).days
            if 70 <= days <= 110:
                quarterly.append(item)
        except Exception:
            continue
    if not quarterly:
        return None, None
    item = sorted(quarterly, key=lambda x: x["end"])[-1]
    return max(0.0, -float(item["val"])), item["end"]


def recent_sec_filings(submission_data, cik):
    recent = submission_data.get("filings", {}).get("recent", {})
    output = []
    forms = recent.get("form", [])
    for index, form in enumerate(forms[:100]):
        if form not in ("10-K", "10-Q", "8-K", "S-1", "S-3", "424B5", "DEF 14A", "3", "4", "5"):
            continue
        accession = recent.get("accessionNumber", [""])[index].replace("-", "")
        document = recent.get("primaryDocument", [""])[index]
        url = (
            f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession}/{document}"
            if accession and document else ""
        )
        output.append({
            "Form": form,
            "Filed": recent.get("filingDate", [""])[index],
            "Description": recent.get("primaryDocDescription", [""])[index],
            "SEC link": url,
        })
    return output


# --------------------------- clinical trial matching ---------------------------

def extract_trial(study):
    protocol = study.get("protocolSection", {})
    ident = protocol.get("identificationModule", {})
    status = protocol.get("statusModule", {})
    design = protocol.get("designModule", {})
    sponsor_module = protocol.get("sponsorCollaboratorsModule", {})
    conditions = protocol.get("conditionsModule", {})
    outcomes = protocol.get("outcomesModule", {})
    sponsor = sponsor_module.get("leadSponsor", {}).get("name", "")
    nct = ident.get("nctId", "")
    primary = outcomes.get("primaryOutcomes", []) or []
    primary_text = " | ".join(
        str(x.get("measure", "")) for x in primary[:3] if x.get("measure")
    )
    return {
        "NCT ID": nct,
        "Title": ident.get("briefTitle"),
        "Status": status.get("overallStatus"),
        "Phase": ", ".join(design.get("phases", [])) or "Not specified",
        "Study type": design.get("studyType"),
        "Enrollment": design.get("enrollmentInfo", {}).get("count"),
        "Start date": status.get("startDateStruct", {}).get("date"),
        "Primary completion": status.get("primaryCompletionDateStruct", {}).get("date"),
        "Study completion": status.get("completionDateStruct", {}).get("date"),
        "Lead sponsor": sponsor,
        "Primary outcome": primary_text,
        "Conditions": "; ".join(conditions.get("conditions", [])[:5]),
        "Trial link": f"https://clinicaltrials.gov/study/{nct}" if nct else "",
    }


def sponsor_match(company, ticker, sponsor, aliases):
    sponsor_norm = normalize_name(sponsor)
    candidates = [company] + aliases.get(ticker, [])
    for candidate in candidates:
        candidate_norm = normalize_name(candidate)
        if candidate_norm and sponsor_norm and (
            candidate_norm in sponsor_norm or sponsor_norm in candidate_norm
        ):
            return True, f"Verified name/alias match: {candidate}"
    return False, "Unverified sponsor association"


def trials_for_company(company, ticker, aliases):
    if not company:
        return []
    queries = [f'"{company}"'] + [
        f'"{alias}"' for alias in aliases.get(ticker, []) if alias.strip()
    ]
    output, seen = [], set()
    for query in queries:
        try:
            studies = clinical_search(query, 30)
        except Exception:
            continue
        for study in studies:
            trial = extract_trial(study)
            nct = trial.get("NCT ID")
            if not nct or nct in seen:
                continue
            seen.add(nct)
            matched, reason = sponsor_match(
                company, ticker, trial.get("Lead sponsor"), aliases
            )
            trial["Ticker"] = ticker if matched else "Unverified lead"
            trial["Association"] = reason
            output.append(trial)
    return output


# --------------------------- transparent 100-point score ---------------------------

def score_company(row, company_trials, runway_target, dilution_assessment):
    """
    Maximum score = 100.
    Clinical evidence 30; cash/runway 20; dilution/financing 20;
    catalysts 15; market opportunity proxy 10; data quality 5.

    Unknown dilution is deliberately NOT treated as clean: without document-level
    warrant/ATM review, the dilution category receives only 8/20 by default.
    """
    parts = {}
    reasons = []
    risks = []
    missing = []

    # 1) Clinical evidence: 0–30
    clinical = 0
    verified = [
        t for t in company_trials
        if t.get("Ticker") == row.get("Ticker")
    ]
    active = [
        t for t in verified
        if t.get("Status") in {"RECRUITING", "ACTIVE_NOT_RECRUITING", "NOT_YET_RECRUITING"}
    ]
    phases = [str(t.get("Phase", "")).upper() for t in active]
    if any("PHASE 3" in p for p in phases):
        clinical += 20
        reasons.append("At least one name-matched active Phase 3 trial")
    elif any("PHASE 2" in p for p in phases):
        clinical += 15
        reasons.append("At least one name-matched active Phase 2 trial")
    elif any("PHASE 1" in p for p in phases):
        clinical += 8
        reasons.append("At least one name-matched active Phase 1 trial")
    elif verified:
        clinical += 3
        risks.append("Matched trial records exist, but no active Phase 1–3 trial was confirmed")
    else:
        missing.append("No trial sponsor match verified")

    best_enrollment = max(
        [number(t.get("Enrollment")) or 0 for t in active], default=0
    )
    if best_enrollment >= 200:
        clinical += 5
        reasons.append("Active trial enrollment is at least 200")
    elif best_enrollment >= 50:
        clinical += 3
    if active:
        clinical += 3
        reasons.append("At least one matched trial is recruiting/active")
    clinical = min(clinical, 30)
    parts["Clinical evidence / 30"] = clinical

    # 2) Cash and runway: 0–20
    financial = 0
    cash = row.get("SEC cash USD")
    runway = row.get("Estimated runway months")
    if cash is not None and cash > 0:
        financial += 5
        reasons.append("Positive reported SEC cash balance")
    else:
        missing.append("SEC cash unavailable or non-positive")
    if runway is not None:
        if runway >= max(runway_target, 18):
            financial += 12
            reasons.append(f"Estimated runway is {runway:.1f} months")
        elif runway >= runway_target:
            financial += 9
            reasons.append(f"Estimated runway meets the {runway_target}-month target")
        elif runway >= 9:
            financial += 5
            risks.append(f"Estimated runway is only {runway:.1f} months")
        else:
            financial += 1
            risks.append(f"Short estimated runway: {runway:.1f} months")
    else:
        missing.append("Runway could not be calculated from SEC cash-flow data")
    if row.get("Quarterly operating cash flow USD") is not None and row["Quarterly operating cash flow USD"] > 0:
        financial += 3
        reasons.append("Positive operating cash flow in latest selected quarter")
    parts["Cash and runway / 20"] = min(financial, 20)

    # 3) Dilution/financing: 0–20. User must explicitly confirm document review.
    dilution_baselines = {
        "Not reviewed — keep score conservative": 8,
        "Reviewed: low dilution risk": 18,
        "Reviewed: moderate dilution risk": 12,
        "Reviewed: high dilution risk": 3,
    }
    dilution = dilution_baselines.get(dilution_assessment, 8)
    if dilution_assessment == "Not reviewed — keep score conservative":
        missing.append("Dilution not manually reviewed; score uses conservative default")
    else:
        reasons.append(f"Manual dilution assessment selected: {dilution_assessment}")
    forms = set(row.get("_recent_forms", []))
    if not forms:
        missing.append("SEC filing history unavailable")
    if "S-1" in forms or "S-3" in forms or "424B5" in forms:
        dilution -= 4
        risks.append("Recent registration/prospectus filing: inspect resale shares, ATM and warrants")
    if "8-K" in forms:
        risks.append("Recent 8-K: inspect financing and material-event details")
    if row.get("Shares outstanding") and row.get("Market cap USD") and row.get("Price USD"):
        implied = row["Shares outstanding"] * row["Price USD"]
        reported = row["Market cap USD"]
        if reported > 0 and abs(implied - reported) / reported < 0.25:
            dilution += 2
            reasons.append("Yahoo share-count/market-cap figures are broadly consistent")
    else:
        missing.append("Share-count cross-check unavailable")
    risks.append("Warrant/ATM/convertible terms are not fully extracted automatically")
    parts["Dilution and financing / 20"] = max(0, min(dilution, 20))

    # 4) Catalysts: 0–15. Trial dates are registry estimates, not FDA decisions.
    catalyst = 0
    future_dates = []
    today = date.today()
    for trial in active:
        d = safe_date(trial.get("Primary completion"))
        if d and d >= today:
            future_dates.append(d)
    if future_dates:
        nearest = min(future_dates)
        months = (nearest.year - today.year) * 12 + nearest.month - today.month
        if months <= 12:
            catalyst += 10
            reasons.append(f"Matched active trial has a registry primary-completion date within about {months} months")
        elif months <= 24:
            catalyst += 7
            reasons.append("Matched active trial has a registry primary-completion date within 24 months")
        else:
            catalyst += 3
        row["Nearest trial primary completion"] = nearest.isoformat()
    elif verified:
        catalyst += 2
        risks.append("No future primary-completion date found for matched trials")
    else:
        missing.append("No verified clinical catalyst date")
    if row.get("Registration/prospectus filing") is False:
        catalyst += 2
    parts["Catalyst visibility / 15"] = min(catalyst, 15)

    # 5) Market opportunity proxy: 0–10. This is not TAM validation.
    market = 0
    cap = row.get("Market cap USD")
    if cap and cap > 0:
        if cap <= 50e6:
            market += 6
            reasons.append("Micro-cap valuation leaves room for large percentage moves — with high failure/dilution risk")
        elif cap <= 150e6:
            market += 5
        elif cap <= 300e6:
            market += 3
        else:
            market += 1
    else:
        missing.append("Market capitalization unavailable")
    if verified and active:
        market += 2
    if row.get("Industry") and any(
        term in str(row.get("Industry")).lower()
        for term in ("biotech", "biotechnology", "biopharma", "pharmaceutical")
    ):
        market += 2
    parts["Market opportunity proxy / 10"] = min(market, 10)

    # 6) Data quality: 0–5
    quality = 0
    if row.get("SEC status") == "Retrieved":
        quality += 2
    if row.get("Price USD") is not None and row.get("Market cap USD") is not None:
        quality += 1
    if verified:
        quality += 1
    if row.get("SEC cash date"):
        quality += 1
    parts["Data quality / 5"] = min(quality, 5)

    total = sum(parts.values())
    # Prevent misleading near-perfect scores when key categories are not verified.
    if row.get("SEC status") != "Retrieved":
        total = min(total, 69)
    if not verified:
        total = min(total, 74)
    if row.get("Shares outstanding") is None:
        total = min(total, 89)

    if total >= 90:
        rating = "90–100: Exceptional evidence — still high biotech risk"
    elif total >= 80:
        rating = "80–89: Very strong research profile"
    elif total >= 70:
        rating = "70–79: Attractive but material risks remain"
    elif total >= 55:
        rating = "55–69: Mixed / speculative"
    else:
        rating = "0–54: Weak evidence or major unresolved risks"

    row["Score / 100"] = total
    row["Rating"] = rating
    row["Score breakdown"] = " | ".join(f"{k}: {v}" for k, v in parts.items())
    row["Positive evidence"] = "; ".join(reasons) if reasons else "No strong positive evidence verified"
    row["Key risks / missing data"] = "; ".join(dict.fromkeys(risks + missing)) or "No major automated flags; manual review still required"
    row["Score confidence"] = (
        "High" if quality >= 4 and verified and row.get("Shares outstanding") is not None
        else "Medium" if quality >= 2
        else "Low"
    )
    return row


# --------------------------- company analysis ---------------------------

def analyze(ticker, cik_map, runway_target, aliases):
    row = {"Ticker": ticker}
    try:
        row.update({
            key: value for key, value in market_data(ticker).items()
            if value is not None
        })
    except Exception as error:
        row["Market data note"] = str(error)[:160]

    cik = cik_map.get(ticker)
    if not cik:
        row["SEC status"] = "No SEC CIK mapping found"
        return row, [], []

    row["CIK"] = cik
    filings = []
    try:
        facts = company_facts(cik)
        cash, cash_date = cash_and_date(facts)
        burn, burn_date = quarterly_burn(facts)
        row["SEC cash USD"] = cash
        row["SEC cash date"] = cash_date
        row["Cash-flow quarter end"] = burn_date
        row["Quarterly operating cash flow USD"] = None if burn is None else -burn
        if cash is not None and burn is not None and burn > 0:
            row["Estimated runway months"] = round(cash / burn * 3, 1)
        else:
            row["Estimated runway months"] = None
            row["Runway note"] = "Not calculated: missing quarterly operating cash use or no cash burn"
    except Exception as error:
        row["SEC facts note"] = str(error)[:160]

    try:
        filings = recent_sec_filings(submissions(cik), cik)
        row["_recent_forms"] = [x["Form"] for x in filings[:30]]
        forms = row["_recent_forms"]
        row["Recent SEC filings"] = ", ".join(
            f'{x["Form"]} {x["Filed"]}' for x in filings[:10]
        )
        row["Registration/prospectus filing"] = any(
            form in forms for form in ("S-1", "S-3", "424B5")
        )
        row["Form 4 filed"] = "4" in forms
        row["SEC status"] = "Retrieved"
    except Exception as error:
        row["SEC status"] = str(error)[:160]
        row["_recent_forms"] = []

    company = row.get("Company")
    trials = trials_for_company(company, ticker, aliases)
    row = score_company(row, trials, runway_target, dilution_assessment)
    return row, filings, trials


# --------------------------- explanation / UI ---------------------------

with st.expander("How the 0–100 score works", expanded=False):
    st.markdown("""
    | Category | Maximum | What is assessed |
    |---|---:|---|
    | Clinical evidence | 30 | Name-matched active trial phase, enrollment and status |
    | Cash and runway | 20 | SEC-reported cash and estimated operating cash runway |
    | Dilution and financing | 20 | SEC registration alerts and basic share-count cross-check |
    | Catalyst visibility | 15 | Registry primary-completion dates for matched active trials |
    | Market opportunity proxy | 10 | Market-cap range and verified pipeline presence |
    | Data quality | 5 | Availability and consistency of key source data |

    **Important:** V6 does not automatically extract every warrant, ATM, convertible,
    resale registration or fully diluted share count from SEC documents. The manual
    dilution selector is an explicit user assessment and should only be changed after
    document review. Missing data is not treated as positive evidence. A score near
    100 should be rare and requires strong verified evidence across every category.
    """)

st.markdown("### What V6 checks")
st.write(
    "Nasdaq exchange labels are used for discovery; SEC XBRL and filing submissions "
    "are used for reported financials and filing alerts; Yahoo Finance supplies market "
    "data; ClinicalTrials.gov supplies trial records. Trial attribution requires an "
    "exact normalized company/alias match to the lead sponsor."
)
st.info(
    "Limitations: V6 does not yet read every SEC filing's full text, calculate a verified "
    "fully diluted share count, validate total addressable market, independently verify "
    "FDA/PDUFA dates, or predict clinical success. Registry completion dates are estimates."
)

if run:
    if mode == "Enter tickers":
        tickers = list(dict.fromkeys(
            clean_ticker(value)
            for value in re.split(r"[,;\s]+", tickers_text)
            if clean_ticker(value)
        ))
        st.info("Universe: manually entered tickers")
    else:
        try:
            with st.spinner("Finding exchange-listed biotech/pharma candidates..."):
                discovered = discover_biotech()
            low, high = min_cap * 1e6, max_cap * 1e6
            eligible = [
                item for item in discovered
                if item["Market cap USD"] is not None
                and low <= item["Market cap USD"] <= high
            ]
            eligible.sort(key=lambda item: item["Market cap USD"])
            tickers = [item["Ticker"] for item in eligible[:limit]]
            st.info(
                f"Found {len(discovered)} biotech/pharma-labelled candidates; "
                f"{len(tickers)} meet the market-cap filters."
            )
            if eligible:
                st.dataframe(
                    pd.DataFrame(eligible[:limit]),
                    use_container_width=True, hide_index=True
                )
        except Exception as error:
            tickers = []
            st.error(f"Discovery failed: {error}. Try manual ticker mode.")

    if not tickers:
        st.error("No tickers selected. Enter symbols or widen the discovery market-cap range.")
        st.stop()

    with st.spinner("Loading SEC ticker/CIK reference..."):
        try:
            cik_map = sec_tickers()
        except Exception as error:
            cik_map = {}
            st.error(f"SEC ticker map unavailable: {error}")

    rows, filing_rows, trial_rows = [], [], []
    progress = st.progress(0)
    status = st.empty()

    for index, ticker in enumerate(tickers):
        status.write(f"Scanning {ticker} ({index + 1}/{len(tickers)})")
        try:
            company_row, filings, trials = analyze(
                ticker, cik_map, preferred_runway, ALIASES
            )
            rows.append(company_row)
            filing_rows.extend([{"Ticker": ticker, **item} for item in filings])
            trial_rows.extend(trials)
        except Exception as error:
            rows.append({
                "Ticker": ticker,
                "Scan error": str(error)[:180],
                "Score / 100": 0,
                "Rating": "Scan error",
            })
        progress.progress((index + 1) / len(tickers))
        time.sleep(0.12)

    status.empty()
    progress.empty()

    # General clinical search: shown as unassigned leads, never credited to a ticker.
    if trial_query.strip():
        try:
            general = clinical_search(trial_query, 50)
            existing = {item.get("NCT ID") for item in trial_rows}
            for study in general:
                trial = extract_trial(study)
                if trial.get("NCT ID") and trial["NCT ID"] not in existing:
                    trial["Ticker"] = "Unassigned general-search lead"
                    trial["Association"] = "General search result; not attributed to a scanned company"
                    trial_rows.append(trial)
                    existing.add(trial["NCT ID"])
        except Exception as error:
            st.warning(f"General trial search failed: {error}")

    company_df = pd.DataFrame(rows)
    if "Score / 100" in company_df.columns:
        company_df = company_df.sort_values(
            "Score / 100", ascending=False, na_position="last"
        )

    st.subheader("1. Company ranking — 0 to 100")
    st.caption(
        "This is an evidence-quality research score, not a probability of success, "
        "expected return or recommendation to buy."
    )
    preferred_cols = [
        "Ticker", "Company", "Score / 100", "Rating", "Score confidence",
        "Price USD", "Market cap USD", "SEC cash USD", "Estimated runway months",
        "Nearest trial primary completion", "Positive evidence", "Key risks / missing data"
    ]
    display_cols = [c for c in preferred_cols if c in company_df.columns]
    st.dataframe(
        company_df[display_cols] if display_cols else company_df,
        use_container_width=True, hide_index=True
    )
    st.download_button(
        "⬇️ Download V6 company ranking CSV",
        company_df.to_csv(index=False).encode("utf-8"),
        "biotech_scan_v6.csv", "text/csv"
    )

    st.subheader("2. Individual company scorecards")
    for _, company in company_df.iterrows():
        ticker = company.get("Ticker", "Unknown")
        score = company.get("Score / 100", 0)
        with st.expander(f"{ticker} — {score}/100 — {company.get('Rating', '')}"):
            st.write(f"**Company:** {company.get('Company', 'N/A')}")
            st.write(f"**Confidence:** {company.get('Score confidence', 'N/A')}")
            st.write(f"**Breakdown:** {company.get('Score breakdown', 'N/A')}")
            st.write(f"**Positive evidence:** {company.get('Positive evidence', 'N/A')}")
            st.write(f"**Risks / missing data:** {company.get('Key risks / missing data', 'N/A')}")
            st.write(
                f"**Market cap:** {fmt_money(company.get('Market cap USD'))}  |  "
                f"**SEC cash:** {fmt_money(company.get('SEC cash USD'))}  |  "
                f"**Runway:** {company.get('Estimated runway months', 'N/A')} months"
            )

    st.subheader("3. SEC filings and dilution alerts")
    st.write(
        "Filing forms are only alerts. Open the source documents and inspect warrants, "
        "ATM capacity/usage, convertibles, resale shares, reverse splits and changes "
        "in shares outstanding."
    )
    if filing_rows:
        filing_df = pd.DataFrame(filing_rows)
        st.dataframe(
            filing_df, use_container_width=True, hide_index=True,
            column_config={"SEC link": st.column_config.LinkColumn("Open SEC filing")}
        )
        st.download_button(
            "⬇️ Download SEC filings CSV",
            filing_df.to_csv(index=False).encode("utf-8"),
            "biotech_sec_filings_v6.csv", "text/csv"
        )
    else:
        st.info("No SEC filing records returned.")

    st.subheader("4. Clinical-trial results")
    if trial_rows:
        trials_df = pd.DataFrame(trial_rows).drop_duplicates(
            subset=["NCT ID"], keep="first"
        )
        st.dataframe(
            trials_df, use_container_width=True, hide_index=True,
            column_config={"Trial link": st.column_config.LinkColumn("ClinicalTrials.gov")}
        )
        st.download_button(
            "⬇️ Download clinical-trial CSV",
            trials_df.to_csv(index=False).encode("utf-8"),
            "biotech_trials_v6.csv", "text/csv"
        )
    else:
        st.info("No trial records returned. Try a broader search.")

    st.subheader("5. How to interpret investment potential")
    st.markdown("""
    - **90–100:** exceptional evidence profile, not a safe investment. Recheck every primary document.
    - **80–89:** very strong research profile; compare valuation, competition and financing.
    - **70–79:** potentially attractive, but material risks remain.
    - **55–69:** speculative or mixed evidence.
    - **Below 55:** weak evidence, short runway or unresolved risks.

    A possible 5x or 10x outcome requires more than a high score. It depends on current
    market capitalization, fully diluted share count, probability of clinical success,
    commercial market size, pricing, competition, cash needs and future financing.
    V6 deliberately does not label a company a 5x/10x candidate until those inputs
    have been independently reviewed.
    """)

    st.subheader("6. Due-diligence checklist")
    checklist = [
        "Read the latest 10-Q/10-K and check the cash date and restricted cash.",
        "Compare at least 3–4 quarters of operating cash flow.",
        "Read S-1/S-3, 424B5 and 8-K documents for ATM, warrants, convertibles and resale shares.",
        "Calculate fully diluted shares using actual instrument terms and exercise prices.",
        "Verify insider Form 4 transaction codes; distinguish open-market buys from awards or tax withholding.",
        "Confirm trial sponsor, phase, enrollment, endpoints, status and registry update date.",
        "Verify FDA designations, decisions and PDUFA dates from official FDA/company primary sources.",
        "Check commercial market size, competing treatments, reimbursement and partnerships.",
        "Build bear/base/bull valuation scenarios using fully diluted shares."
    ]
    for item in checklist:
        st.markdown(f"- [ ] {item}")

else:
    st.info("Choose a universe in the sidebar and press Run V6 scan.")
    st.markdown("**Suggested first test:**")
    st.code("ICU, CRVO")
    st.markdown(
        "**Workflow:** discover candidates → rank evidence → inspect cash/runway → "
        "review dilution → verify clinical pipeline → build valuation scenarios."
    )
