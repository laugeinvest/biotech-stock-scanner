import re
import time
from datetime import date, datetime

import pandas as pd
import requests
import streamlit as st
import yfinance as yf

# ============================================================
# BIOTECH STOCK SCANNER V8
# Evidence score + investment-potential scenarios
# ============================================================

st.set_page_config(page_title="Biotech Stock Scanner V8", page_icon="🧬", layout="wide")
st.title("🧬 Biotech Stock Scanner V8 — Clinical Match & Dilution Research")
st.caption("Small-cap discovery • clinical pipeline • cash runway • dilution alerts • catalysts • 5x/10x scenarios")
st.warning(
    "Research tool only — not investment advice. Automated flags are leads, not proof. "
    "A high score is not a probability of success or a return forecast. Verify primary documents."
)

NASDAQ_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.nasdaq.com",
    "Referer": "https://www.nasdaq.com/",
}
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
CTG_BASE = "https://clinicaltrials.gov/api/v2/studies"


def clean_ticker(value):
    return str(value or "").strip().upper().replace("$", "")


def normalize_name(value):
    value = str(value or "").lower()
    value = re.sub(r"\b(incorporated|inc|corporation|corp|company|co|limited|ltd|plc|llc|holdings|holding)\b", " ", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def number(value):
    try:
        s = str(value).replace("$", "").replace(",", "").strip()
        if not s or s.upper() in {"N/A", "--", "NONE", "NAN"}:
            return None
        mult = {"T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3}.get(s[-1:].upper(), 1)
        if mult != 1:
            s = s[:-1]
        return float(s) * mult
    except Exception:
        return None


def safe_date(value):
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except Exception:
        return None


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


def parse_aliases(raw_text):
    result = {}
    for line in raw_text.splitlines():
        if ":" not in line:
            continue
        ticker, names = line.split(":", 1)
        ticker = clean_ticker(ticker)
        if ticker:
            result[ticker] = [x.strip() for x in names.split(";") if x.strip()]
    return result


with st.sidebar:
    st.header("Scan settings")
    mode = st.radio("Universe", ["Enter tickers", "Discover listed biotech candidates"])
    tickers_text = st.text_area("Tickers", "ICU, CRVO", help="Comma- or line-separated ticker symbols.")
    aliases_text = st.text_area(
        "Company / trial-sponsor aliases",
        "ICU: SeaStar Medical; SeaStar Medical Holding\nCRVO: CervoMed; Diffusion Pharmaceuticals",
        help="One company per line: TICKER: alias 1; alias 2. Add former names, subsidiaries and trial sponsors only when documented.",
    )
    min_cap = st.number_input("Minimum market cap (USD millions)", min_value=0, value=5, step=5)
    max_cap = st.number_input("Maximum market cap (USD millions)", min_value=1, value=1000, step=25)
    limit = st.slider("Maximum discovery candidates", 10, 150, 40, 5)
    preferred_runway = st.number_input("Preferred runway (months)", 0, 60, 18)
    trial_query = st.text_input("General clinical-trial search", "acute kidney injury OR sepsis")
    sec_email = st.text_input("SEC contact email", "", placeholder="name@example.com")
    st.divider()
    st.subheader("Manual due diligence")
    dilution_review = st.selectbox(
        "Dilution review",
        ["Not reviewed", "Low — documents checked", "Moderate — documents checked", "High — documents checked"],
        help="Only mark reviewed after checking warrant, ATM, convertible and resale terms in SEC filings.",
    )
    insider_review = st.selectbox("Insider activity review", ["Not reviewed", "Verified open-market buying", "Mixed / neutral", "Selling or no supportive buying"])
    fda_catalyst_review = st.selectbox("FDA catalyst review", ["Not verified", "Official catalyst verified within 12 months", "Official catalyst verified in 12–24 months", "No near-term official catalyst"])
    market_opportunity = st.selectbox("Commercial market evidence", ["Not assessed", "Large market + differentiated product", "Medium market / competitive", "Small market or crowded field"])
    st.caption("These manual selections affect the research score. They are not independently verified by the app.")
    run = st.button("🚀 Run V8 scan", type="primary", use_container_width=True)

if not sec_email.strip() or "@" not in sec_email or "." not in sec_email.split("@")[-1]:
    st.info("Enter a valid contact email in the sidebar before scanning. SEC requests require an identifying User-Agent.")
    st.stop()

SEC_HEADERS = {"User-Agent": f"BiotechStockScanner/8.0 {sec_email.strip()}"}
ALIASES = parse_aliases(aliases_text)


# --------------------------- data sources ---------------------------

@st.cache_data(ttl=3600, show_spinner=False)
def sec_tickers():
    r = requests.get(SEC_TICKERS_URL, headers=SEC_HEADERS, timeout=25)
    r.raise_for_status()
    return {clean_ticker(x["ticker"]): str(x["cik_str"]).zfill(10) for x in r.json().values() if x.get("ticker")}


@st.cache_data(ttl=1800, show_spinner=False)
def discover_biotech():
    params = {"tableonly": "true", "limit": "5000", "offset": "0", "exchange": "nasdaq,nyse"}
    r = requests.get("https://api.nasdaq.com/api/screener/stocks", params=params, headers=NASDAQ_HEADERS, timeout=35)
    r.raise_for_status()
    rows = r.json().get("data", {}).get("data", []) or []
    out = []
    for item in rows:
        label = " ".join(str(item.get(k, "") or "") for k in ("sector", "industry", "name")).lower()
        if item.get("symbol") and any(w in label for w in ("biotechnology", "biopharmaceutical", "biotech", "pharmaceutical")):
            out.append({"Ticker": clean_ticker(item.get("symbol")), "Company": item.get("name"), "Sector": item.get("sector"), "Industry": item.get("industry"), "Market cap USD": number(item.get("marketCap"))})
    return out


@st.cache_data(ttl=3600, show_spinner=False)
def company_facts(cik):
    r = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", headers=SEC_HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


@st.cache_data(ttl=1800, show_spinner=False)
def submissions(cik):
    r = requests.get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers=SEC_HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


@st.cache_data(ttl=900, show_spinner=False)
def market_data(ticker):
    instrument = yf.Ticker(ticker)
    try:
        info = instrument.get_info()
    except Exception:
        info = {}
    price = None
    try:
        hist = instrument.history(period="5d")
        closes = hist["Close"].dropna() if not hist.empty else pd.Series(dtype=float)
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
    params = {"query.term": query, "pageSize": size, "format": "json", "sort": "LastUpdatePostDate:desc"}
    r = requests.get(CTG_BASE, params=params, timeout=30)
    r.raise_for_status()
    return r.json().get("studies", [])


# --------------------------- SEC extraction ---------------------------

def facts_values(data, tags):
    gaap = data.get("facts", {}).get("us-gaap", {})
    for tag in tags:
        values = []
        for unit, group in gaap.get(tag, {}).get("units", {}).items():
            values.extend({**x, "_tag": tag, "_unit": unit} for x in group if x.get("end") and x.get("val") is not None)
        if values:
            return values
    return []


def cash_and_date(data):
    values = facts_values(data, ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"])
    values = [x for x in values if not x.get("start")]
    if not values:
        return None, None
    item = sorted(values, key=lambda x: x["end"])[-1]
    return float(item["val"]), item["end"]


def quarterly_burn(data):
    values = facts_values(data, ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"])
    quarterly = []
    for item in values:
        if not item.get("start"):
            continue
        try:
            days = (datetime.strptime(item["end"], "%Y-%m-%d") - datetime.strptime(item["start"], "%Y-%m-%d")).days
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
    for i, form in enumerate(forms[:100]):
        if form not in ("10-K", "10-Q", "8-K", "S-1", "S-3", "424B5", "DEF 14A", "3", "4", "5"):
            continue
        accession = recent.get("accessionNumber", [""])[i].replace("-", "")
        document = recent.get("primaryDocument", [""])[i]
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession}/{document}" if accession and document else ""
        output.append({"Form": form, "Filed": recent.get("filingDate", [""])[i], "Description": recent.get("primaryDocDescription", [""])[i], "SEC link": url})
    return output


# --------------------------- trial matching ---------------------------

def extract_trial(study):
    """Extract trial metadata and all organization fields useful for attribution."""
    p = study.get("protocolSection", {})
    ident = p.get("identificationModule", {})
    status = p.get("statusModule", {})
    design = p.get("designModule", {})
    sponsor_mod = p.get("sponsorCollaboratorsModule", {})
    outcomes = p.get("outcomesModule", {})
    conditions = p.get("conditionsModule", {})
    desc = p.get("descriptionModule", {})
    lead_sponsor = sponsor_mod.get("leadSponsor", {}).get("name", "")
    collaborators = [
        x.get("name", "") for x in (sponsor_mod.get("collaborators", []) or [])
        if x.get("name")
    ]
    responsible_party = p.get("sponsorCollaboratorsModule", {}).get("responsibleParty", {})
    responsible_affiliation = responsible_party.get("investigatorAffiliation", "")
    org = ident.get("orgFullName", "")
    primary = outcomes.get("primaryOutcomes", []) or []
    nct = ident.get("nctId", "")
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
        "Last updated": status.get("studyFirstPostDateStruct", {}).get("date"),
        "Lead sponsor": lead_sponsor,
        "Collaborators": "; ".join(collaborators),
        "Organization": org,
        "Responsible party affiliation": responsible_affiliation,
        "Brief summary": desc.get("briefSummary", ""),
        "Primary outcome": " | ".join(
            str(x.get("measure", "")) for x in primary[:3] if x.get("measure")
        ),
        "Conditions": "; ".join(conditions.get("conditions", [])[:5]),
        "Trial link": f"https://clinicaltrials.gov/study/{nct}" if nct else "",
    }


def _name_is_exact_match(candidate, organization):
    """
    Conservative phrase match after normalization.
    Reject very short names to reduce accidental matches (e.g. generic acronyms).
    """
    c = normalize_name(candidate)
    o = normalize_name(organization)
    if not c or not o or len(c.replace(" ", "")) < 5:
        return False
    return f" {c} " in f" {o} " or f" {o} " in f" {c} "


def sponsor_match(company, ticker, trial, aliases):
    """
    Match only named organization fields: lead sponsor, collaborators, organization.
    Disease/title keyword matches are deliberately not enough.
    """
    organizations = [
        trial.get("Lead sponsor", ""),
        trial.get("Organization", ""),
        trial.get("Responsible party affiliation", ""),
    ]
    organizations.extend(
        x.strip() for x in str(trial.get("Collaborators", "")).split(";") if x.strip()
    )
    candidates = [company] + aliases.get(ticker, [])
    for candidate in candidates:
        for organization in organizations:
            if _name_is_exact_match(candidate, organization):
                return True, f"Organization field matched alias '{candidate}' ({organization})"
    return False, "No exact company/alias match in sponsor, collaborator or organization fields"


def trials_for_company(company, ticker, aliases):
    candidates = ([company] if company else []) + aliases.get(ticker, [])
    if not candidates:
        return []
    queries = list(dict.fromkeys(f'"{name}"' for name in candidates if name.strip()))
    output, seen = [], set()
    for query in queries:
        try:
            studies = clinical_search(query, 50)
        except Exception:
            continue
        for study in studies:
            trial = extract_trial(study)
            nct = trial.get("NCT ID")
            if not nct or nct in seen:
                continue
            seen.add(nct)
            matched, reason = sponsor_match(company, ticker, trial, aliases)
            trial["Ticker"] = ticker if matched else "Unverified lead"
            trial["Association"] = reason
            trial["Attribution confidence"] = "Organization-field match" if matched else "Unverified"
            output.append(trial)
    return output


# --------------------------- score and scenarios ---------------------------

def score_company(row, trials, runway_target, dilution_review, insider_review, fda_review, market_review):
    points, positives, risks, missing = {}, [], [], []
    ticker = row.get("Ticker")
    verified = [
        t for t in trials
        if t.get("Ticker") == ticker
        and t.get("Attribution confidence") == "Organization-field match"
    ]
    active = [
        t for t in verified
        if t.get("Status") in {"RECRUITING", "ACTIVE_NOT_RECRUITING", "NOT_YET_RECRUITING"}
    ]
    row["Verified company trials"] = len(verified)
    row["Verified active company trials"] = len(active)

    # Clinical evidence: 25
    c = 0
    phases = [str(t.get("Phase", "")).upper() for t in active]
    if any("PHASE 3" in p for p in phases):
        c += 16; positives.append("Name-matched active Phase 3 trial found")
    elif any("PHASE 2" in p for p in phases):
        c += 12; positives.append("Name-matched active Phase 2 trial found")
    elif any("PHASE 1" in p for p in phases):
        c += 7; positives.append("Name-matched active Phase 1 trial found")
    elif verified:
        c += 2; risks.append("Matched registry record found, but no active Phase 1–3 trial confirmed")
    else:
        missing.append("No trial sponsor match verified")
    max_enrol = max([number(t.get("Enrollment")) or 0 for t in active], default=0)
    if max_enrol >= 200: c += 5
    elif max_enrol >= 50: c += 3
    if active: c += 4
    points["Clinical evidence / 25"] = min(c, 25)

    # Cash runway: 20
    f = 0
    cash, runway = row.get("SEC cash USD"), row.get("Estimated runway months")
    if cash is not None and cash > 0:
        f += 5; positives.append("Positive SEC-reported cash balance")
    else: missing.append("SEC cash unavailable or non-positive")
    if runway is not None:
        if runway >= max(runway_target, 18): f += 12; positives.append(f"Estimated cash runway {runway:.1f} months")
        elif runway >= runway_target: f += 9
        elif runway >= 9: f += 5; risks.append(f"Limited estimated runway: {runway:.1f} months")
        else: f += 1; risks.append(f"Short estimated runway: {runway:.1f} months")
    else: missing.append("Runway unavailable from selected SEC cash-flow data")
    if row.get("Quarterly operating cash flow USD") is not None and row["Quarterly operating cash flow USD"] > 0: f += 3
    points["Cash and runway / 20"] = min(f, 20)

    # Dilution: 20, conservative default
    dmap = {"Not reviewed": 7, "Low — documents checked": 18, "Moderate — documents checked": 12, "High — documents checked": 2}
    d = dmap[dilution_review]
    if dilution_review == "Not reviewed": missing.append("Warrants/ATM/convertibles not manually reviewed")
    else: positives.append(f"Manual dilution assessment: {dilution_review}")
    forms = set(row.get("_recent_forms", []))
    if forms.intersection({"S-1", "S-3", "424B5"}):
        d -= 3; risks.append("Recent registration/prospectus filing — inspect resale shares, ATM and warrants")
    if "8-K" in forms: risks.append("Recent 8-K — inspect financing and material events")
    if row.get("Shares outstanding") is None: missing.append("Shares outstanding unavailable")
    else: d += 1
    if insider_review == "Verified open-market buying": d += 2; positives.append("User marked open-market insider buying as verified")
    elif insider_review == "Selling or no supportive buying": risks.append("Insider review did not identify supportive open-market buying")
    else: missing.append("Insider transactions not manually verified")
    points["Dilution and financing / 20"] = max(0, min(d, 20))

    # Catalyst: 15
    cat = 0
    future = []
    today = date.today()
    for t in active:
        dt = safe_date(t.get("Primary completion"))
        if dt and dt >= today: future.append(dt)
    if future:
        near = min(future)
        months = (near.year - today.year) * 12 + near.month - today.month
        cat += 5 if months <= 12 else 3 if months <= 24 else 1
        row["Nearest trial primary completion"] = near.isoformat()
        risks.append("ClinicalTrials.gov completion date is an estimate, not an FDA decision date")
    if fda_review == "Official catalyst verified within 12 months": cat += 10; positives.append("Manual review: official FDA catalyst verified within 12 months")
    elif fda_review == "Official catalyst verified in 12–24 months": cat += 7
    elif fda_review == "No near-term official catalyst": cat += 1
    else: missing.append("FDA/PDUFA catalyst not verified from official sources")
    points["Catalyst visibility / 15"] = min(cat, 15)

    # Market opportunity: 10; explicitly a proxy unless manually reviewed
    m = 0
    cap = row.get("Market cap USD")
    if cap and cap > 0:
        m += 4 if cap <= 50e6 else 3 if cap <= 150e6 else 2 if cap <= 300e6 else 1
    else: missing.append("Market cap unavailable")
    if market_review == "Large market + differentiated product": m += 6; positives.append("Manual review: large market and differentiated product")
    elif market_review == "Medium market / competitive": m += 4
    elif market_review == "Small market or crowded field": m += 1; risks.append("Manual review: smaller or crowded commercial market")
    else: missing.append("Commercial market size/differentiation not assessed")
    points["Market opportunity / 10"] = min(m, 10)

    # Data quality: 10
    q = 0
    if row.get("SEC status") == "Retrieved": q += 3
    if row.get("Price USD") is not None and row.get("Market cap USD") is not None: q += 2
    if verified: q += 2
    if row.get("SEC cash date"): q += 2
    if row.get("Shares outstanding") is not None: q += 1
    points["Data quality / 10"] = min(q, 10)

    total = sum(points.values())
    # Hard caps stop missing critical evidence from generating a misleading top score.
    if row.get("SEC status") != "Retrieved": total = min(total, 59)
    if not verified: total = min(total, 64)
    if dilution_review == "Not reviewed": total = min(total, 79)
    if fda_review == "Not verified" or market_review == "Not assessed": total = min(total, 89)

    rating = "Exceptional evidence profile" if total >= 90 else "Very strong research profile" if total >= 80 else "Promising — material risks remain" if total >= 70 else "Speculative / mixed evidence" if total >= 55 else "Weak evidence or major unresolved risks"
    row["Score / 100"] = total
    row["Rating"] = rating
    row["Score breakdown"] = " | ".join(f"{k}: {v}" for k, v in points.items())
    row["Positive evidence"] = "; ".join(positives) or "No strong positive evidence verified"
    row["Key risks / missing data"] = "; ".join(dict.fromkeys(risks + missing)) or "No major automated flags; manual review still required"
    row["Score confidence"] = "High" if q >= 8 and verified and dilution_review != "Not reviewed" else "Medium" if q >= 5 else "Low"
    return row


def scenario_table(row, dilution_pct, target_multiple_values):
    price = row.get("Price USD")
    shares = row.get("Shares outstanding")
    if not price or not shares or price <= 0 or shares <= 0:
        return pd.DataFrame(), "Unavailable: price or shares outstanding missing"
    current_cap = row.get("Market cap USD") or price * shares
    diluted_shares = shares * (1 + dilution_pct / 100)
    out = []
    for mult in target_multiple_values:
        target_cap = current_cap * mult
        target_price = target_cap / diluted_shares
        out.append({
            "Scenario": f"{mult}x market cap",
            "Target market cap USD": target_cap,
            "Assumed diluted shares": diluted_shares,
            "Implied share price USD": target_price,
            "Upside from current price": (target_price / price - 1) * 100,
        })
    return pd.DataFrame(out), "Illustrative only: assumes target market cap multiples and a user-entered dilution percentage. Not a price target."


def analyze(ticker, cik_map, runway_target, aliases, reviews):
    row = {"Ticker": ticker}
    try:
        row.update({k: v for k, v in market_data(ticker).items() if v is not None})
    except Exception as e:
        row["Market data note"] = str(e)[:160]
    cik = cik_map.get(ticker)
    if not cik:
        row["SEC status"] = "No SEC CIK mapping found"
        trials = trials_for_company(row.get("Company"), ticker, aliases)
        row = score_company(row, trials, runway_target, *reviews)
        return row, [], trials
    row["CIK"] = cik
    try:
        facts = company_facts(cik)
        cash, cash_date = cash_and_date(facts)
        burn, burn_date = quarterly_burn(facts)
        row["SEC cash USD"], row["SEC cash date"] = cash, cash_date
        row["Cash-flow quarter end"] = burn_date
        row["Quarterly operating cash flow USD"] = None if burn is None else -burn
        row["Estimated runway months"] = round(cash / burn * 3, 1) if cash is not None and burn is not None and burn > 0 else None
    except Exception as e:
        row["SEC facts note"] = str(e)[:160]
    filings = []
    try:
        filings = recent_sec_filings(submissions(cik), cik)
        row["_recent_forms"] = [x["Form"] for x in filings[:30]]
        row["Recent SEC filings"] = ", ".join(f'{x["Form"]} {x["Filed"]}' for x in filings[:12])
        row["Registration/prospectus filing"] = bool(set(row["_recent_forms"]).intersection({"S-1", "S-3", "424B5"}))
        row["Form 4 filed"] = "4" in row["_recent_forms"]
        row["SEC status"] = "Retrieved"
    except Exception as e:
        row["SEC status"] = str(e)[:160]
        row["_recent_forms"] = []
    trials = trials_for_company(row.get("Company"), ticker, aliases)
    row = score_company(row, trials, runway_target, *reviews)
    return row, filings, trials


with st.expander("How V8 scores companies", expanded=False):
    st.markdown("""
    | Category | Max | Purpose |
    |---|---:|---|
    | Clinical evidence | 25 | Exact organization-field match in sponsor/collaborator/organization, then phase, enrollment and status |
    | Cash and runway | 20 | SEC cash and a rough estimate based on one quarterly cash-use period |
    | Dilution and financing | 20 | Conservative default plus manual document review and filing alerts |
    | Catalyst visibility | 15 | Registry completion dates plus manually verified official FDA catalyst |
    | Market opportunity | 10 | Market-cap proxy plus manual market/differentiation assessment |
    | Data quality | 10 | Availability of SEC, market, trial and share-count data |

    **A 99/100 is intentionally difficult.** Clinical points require an exact organization-field match; broad disease-search results are never credited. Missing dilution, FDA, market or clinical evidence is not treated as positive. The score measures research evidence quality, not investment return probability.
    """)

st.markdown("### Important V8 limitations")
st.info(
    "V8 improves trial attribution by checking lead sponsor, collaborators and organization fields against company names/aliases. "
    "Broad disease-search results remain unverified and never add points. SEC filing types are alerts: V8 does not yet calculate a verified fully diluted share count or automatically extract every warrant/ATM/convertible term. "
    "Form 4 presence is not proof of insider buying. FDA/PDUFA and commercial-market inputs still require primary-document verification. "
    "Runway is a rough estimate from one quarterly cash-flow period."
)

if run:
    if mode == "Enter tickers":
        tickers = list(dict.fromkeys(clean_ticker(x) for x in re.split(r"[,;\s]+", tickers_text) if clean_ticker(x)))
    else:
        try:
            with st.spinner("Discovering listed biotech/pharma candidates..."):
                discovered = discover_biotech()
            low, high = min_cap * 1e6, max_cap * 1e6
            eligible = [x for x in discovered if x["Market cap USD"] is not None and low <= x["Market cap USD"] <= high]
            eligible.sort(key=lambda x: x["Market cap USD"])
            tickers = [x["Ticker"] for x in eligible[:limit]]
            st.write(f"Found {len(discovered)} labelled candidates; {len(tickers)} pass market-cap filters.")
            if eligible:
                st.dataframe(pd.DataFrame(eligible[:limit]), use_container_width=True, hide_index=True)
        except Exception as e:
            tickers = []
            st.error(f"Discovery failed: {e}")
    if not tickers:
        st.error("No tickers selected. Enter symbols or widen the discovery market-cap range.")
        st.stop()

    reviews = (dilution_review, insider_review, fda_catalyst_review, market_opportunity)
    with st.spinner("Loading SEC ticker/CIK reference..."):
        try:
            cik_map = sec_tickers()
        except Exception as e:
            cik_map = {}
            st.error(f"SEC ticker map unavailable: {e}")

    rows, filing_rows, trial_rows = [], [], []
    progress, status = st.progress(0), st.empty()
    for i, ticker in enumerate(tickers):
        status.write(f"Scanning {ticker} ({i + 1}/{len(tickers)})")
        try:
            row, filings, trials = analyze(ticker, cik_map, preferred_runway, ALIASES, reviews)
            rows.append(row)
            filing_rows.extend([{"Ticker": ticker, **f} for f in filings])
            trial_rows.extend(trials)
        except Exception as e:
            rows.append({"Ticker": ticker, "Scan error": str(e)[:180], "Score / 100": 0, "Rating": "Scan error"})
        progress.progress((i + 1) / len(tickers))
        time.sleep(0.12)
    status.empty(); progress.empty()

    if trial_query.strip():
        try:
            existing = {t.get("NCT ID") for t in trial_rows}
            for study in clinical_search(trial_query, 50):
                trial = extract_trial(study)
                if trial.get("NCT ID") and trial["NCT ID"] not in existing:
                    trial["Ticker"] = "Unassigned general-search lead"
                    trial["Association"] = "Broad disease/topic search only; never credited to a company score"
                    trial["Attribution confidence"] = "Unverified general lead"
                    trial_rows.append(trial); existing.add(trial["NCT ID"])
        except Exception as e:
            st.warning(f"General trial search failed: {e}")

    df = pd.DataFrame(rows).sort_values("Score / 100", ascending=False, na_position="last")
    st.subheader("1. Company ranking — evidence score")
    st.caption("Not a buy recommendation, success probability, expected return or price target. A 99/100 is not a target: missing primary evidence must keep the score low.")
    cols = ["Ticker", "Company", "Score / 100", "Rating", "Score confidence", "Price USD", "Market cap USD", "SEC cash USD", "Estimated runway months", "Nearest trial primary completion", "Positive evidence", "Key risks / missing data"]
    st.dataframe(df[[c for c in cols if c in df.columns]], use_container_width=True, hide_index=True)
    st.download_button("⬇️ Download V8 company ranking CSV", df.to_csv(index=False).encode("utf-8"), "biotech_scan_v8.csv", "text/csv")

    st.subheader("2. 5x / 10x valuation scenarios")
    dilution_pct = st.slider("Assumed future share dilution for scenarios (%)", 0, 200, 30, 5)
    st.caption("This is a sensitivity assumption, not a prediction. Change it to test financing/dilution outcomes.")
    for _, company in df.iterrows():
        ticker = company.get("Ticker", "Unknown")
        with st.expander(f"{ticker} — scenario analysis"):
            scenarios, note = scenario_table(company, dilution_pct, [2, 3, 5, 10])
            st.write(f"Current market cap: **{fmt_money(company.get('Market cap USD'))}** | Price: **{fmt_money(company.get('Price USD'))}**")
            st.write(note)
            if not scenarios.empty:
                st.dataframe(scenarios, use_container_width=True, hide_index=True, column_config={
                    "Target market cap USD": st.column_config.NumberColumn(format="$%.0f"),
                    "Assumed diluted shares": st.column_config.NumberColumn(format="%.0f"),
                    "Implied share price USD": st.column_config.NumberColumn(format="$%.3f"),
                    "Upside from current price": st.column_config.NumberColumn(format="%.1f%%"),
                })
            else:
                st.info(note)

    st.subheader("3. Individual scorecards")
    for _, company in df.iterrows():
        with st.expander(f"{company.get('Ticker')} — {company.get('Score / 100', 0)}/100 — {company.get('Rating', '')}"):
            st.write(f"**Company:** {company.get('Company', 'N/A')}")
            st.write(f"**Confidence:** {company.get('Score confidence', 'N/A')}")
            st.write(f"**Breakdown:** {company.get('Score breakdown', 'N/A')}")
            st.write(f"**Positive evidence:** {company.get('Positive evidence', 'N/A')}")
            st.write(f"**Risks / missing data:** {company.get('Key risks / missing data', 'N/A')}")
            st.write(f"**Cash:** {fmt_money(company.get('SEC cash USD'))} | **Runway:** {company.get('Estimated runway months', 'N/A')} months | **Shares:** {company.get('Shares outstanding', 'N/A')}")

    st.subheader("4. SEC filings and dilution alerts")
    st.write("Filing types are alerts only. Inspect actual warrant counts, exercise prices, cashless exercise clauses, ATM capacity/usage, convertibles, resale shares and share-count changes.")
    if filing_rows:
        fdf = pd.DataFrame(filing_rows)
        st.dataframe(fdf, use_container_width=True, hide_index=True, column_config={"SEC link": st.column_config.LinkColumn("Open SEC filing")})
        st.download_button("⬇️ Download SEC filings CSV", fdf.to_csv(index=False).encode("utf-8"), "biotech_sec_filings_v8.csv", "text/csv")
    else:
        st.info("No SEC filing records returned.")

    st.subheader("5. Clinical-trial results")
    if trial_rows:
        tdf = pd.DataFrame(trial_rows).drop_duplicates(subset=["NCT ID"], keep="first")
        verified_trials = tdf[tdf.get("Attribution confidence", pd.Series(index=tdf.index, dtype=str)) == "Organization-field match"] if "Attribution confidence" in tdf.columns else pd.DataFrame()
        unverified_trials = tdf[tdf.get("Ticker", pd.Series(index=tdf.index, dtype=str)).isin(["Unverified lead", "Unassigned general-search lead"])]
        st.markdown("**A. Trials attributed by company/organization field**")
        if not verified_trials.empty:
            st.dataframe(verified_trials, use_container_width=True, hide_index=True, column_config={"Trial link": st.column_config.LinkColumn("ClinicalTrials.gov")})
        else:
            st.info("No company trial has passed the organization-field match. This is missing evidence, not proof that no trial exists.")
        st.markdown("**B. Unverified or general-search leads — excluded from company scores**")
        if not unverified_trials.empty:
            st.dataframe(unverified_trials, use_container_width=True, hide_index=True, column_config={"Trial link": st.column_config.LinkColumn("ClinicalTrials.gov")})
        st.download_button("⬇️ Download all clinical-trial leads CSV", tdf.to_csv(index=False).encode("utf-8"), "biotech_trials_v8.csv", "text/csv")
    else:
        st.info("No trial records returned.")

    st.subheader("6. Due-diligence checklist")
    checklist = [
        "Read latest 10-Q/10-K and confirm cash date, restricted cash and subsequent financing.",
        "Compare 3–4 quarters of operating cash flow; one quarter can be unusual.",
        "Read S-1/S-3, 424B5 and 8-K for ATM, warrants, convertibles and resale shares.",
        "Calculate fully diluted shares using instrument counts, exercise prices and cashless terms.",
        "For Form 4, verify transaction code, price, share count and open-market purchase status.",
        "Confirm trial sponsor, phase, enrollment, endpoint, status and registry update date.",
        "Verify FDA designations, decisions and PDUFA dates in official FDA/company documents.",
        "Estimate addressable market, pricing, competition, reimbursement and commercial partners.",
        "Build bear/base/bull valuation cases using fully diluted shares and future cash needs.",
    ]
    for item in checklist:
        st.markdown(f"- [ ] {item}")
else:
    st.info("Choose a universe in the sidebar and press Run V8 scan.")
    st.code("ICU, CRVO")
    st.markdown("**Workflow:** discover → evidence ranking → cash/runway → dilution review → trial/catalyst verification → 5x/10x scenario analysis.")
