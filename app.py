import re
import time
from datetime import datetime
from difflib import SequenceMatcher

import pandas as pd
import requests
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Biotech Stock Scanner V5", page_icon="🧬", layout="wide")
st.title("🧬 Biotech Stock Scanner V5")
st.caption("Small-cap biotech discovery • SEC financial checks • filing alerts • better clinical-trial matching")
st.warning(
    "Research tool only, not investment advice. Automated flags are leads, not proof. "
    "Always verify important financial and clinical details in primary documents."
)

NASDAQ_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.nasdaq.com",
    "Referer": "https://www.nasdaq.com/",
}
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


with st.sidebar:
    st.header("Scan settings")
    mode = st.radio("Universe", ["Enter tickers", "Discover listed biotech candidates"])
    tickers_text = st.text_area("Tickers", "ICU, CRVO", help="Comma- or line-separated ticker symbols.")
    aliases_text = st.text_area(
        "Optional company / trial-sponsor aliases",
        "ICU: SeaStar Medical; SeaStar Medical Holding\nCRVO: CervoMed; Diffusion Pharmaceuticals",
        help="One company per line: TICKER: alias 1; alias 2. Check aliases before relying on trial matches.",
    )
    min_cap = st.number_input("Minimum market cap (USD millions)", min_value=0, value=5, step=5)
    max_cap = st.number_input("Maximum market cap (USD millions)", min_value=1, value=1000, step=25)
    limit = st.slider("Maximum discovery candidates", 10, 150, 40, 5)
    trial_query = st.text_input("Additional general trial search", "acute kidney injury OR sepsis")
    preferred_runway = st.number_input("Preferred minimum runway (months)", 0, 60, 12)
    sec_email = st.text_input("SEC contact email", "", placeholder="name@example.com")
    run = st.button("🚀 Run V5 scan", type="primary", use_container_width=True)

if not sec_email.strip() or "@" not in sec_email or "." not in sec_email.split("@")[-1]:
    st.info("Enter a valid contact email in the sidebar before scanning. The SEC requires an identifying User-Agent.")
    st.stop()

SEC_HEADERS = {"User-Agent": f"BiotechStockScanner/5.0 {sec_email.strip()}"}


def parse_aliases(raw_text):
    result = {}
    for line in raw_text.splitlines():
        if ":" not in line:
            continue
        ticker, aliases = line.split(":", 1)
        ticker = clean_ticker(ticker)
        if ticker:
            result[ticker] = [x.strip() for x in aliases.split(";") if x.strip()]
    return result


ALIASES = parse_aliases(aliases_text)


@st.cache_data(ttl=3600, show_spinner=False)
def sec_tickers():
    response = requests.get(
        "https://www.sec.gov/files/company_tickers.json",
        headers=SEC_HEADERS,
        timeout=25,
    )
    response.raise_for_status()
    data = response.json()
    return {
        clean_ticker(item["ticker"]): str(item["cik_str"]).zfill(10)
        for item in data.values()
        if item.get("ticker")
    }


@st.cache_data(ttl=1800, show_spinner=False)
def discover_biotech():
    params = {"tableonly": "true", "limit": "5000", "offset": "0", "exchange": "nasdaq,nyse"}
    response = requests.get(
        "https://api.nasdaq.com/api/screener/stocks",
        params=params,
        headers=NASDAQ_HEADERS,
        timeout=35,
    )
    response.raise_for_status()
    payload = response.json()
    rows = payload.get("data", {}).get("data", []) or []
    found = []
    for item in rows:
        label = " ".join(
            str(item.get(key, "") or "")
            for key in ("sector", "industry", "name")
        ).lower()
        if item.get("symbol") and any(
            word in label
            for word in ("biotechnology", "biopharmaceutical", "biotech", "pharmaceutical")
        ):
            found.append({
                "Ticker": clean_ticker(item.get("symbol")),
                "Company": item.get("name"),
                "Sector": item.get("sector"),
                "Industry": item.get("industry"),
                "Market cap USD": number(item.get("marketCap")),
            })
    return found


@st.cache_data(ttl=3600, show_spinner=False)
def company_facts(cik):
    response = requests.get(
        f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
        headers=SEC_HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


@st.cache_data(ttl=1800, show_spinner=False)
def submissions(cik):
    response = requests.get(
        f"https://data.sec.gov/submissions/CIK{cik}.json",
        headers=SEC_HEADERS,
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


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
        return None, None, None
    item = sorted(values, key=lambda x: x["end"])[-1]
    return float(item["val"]), item["end"], item["_tag"]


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
        return None, None, None
    item = sorted(quarterly, key=lambda x: x["end"])[-1]
    # Positive burn means cash used in operations during the quarter.
    return max(0.0, -float(item["val"])), item["end"], item["_tag"]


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
    }


@st.cache_data(ttl=900, show_spinner=False)
def clinical_search(query, size=30):
    params = {
        "query.term": query,
        "pageSize": size,
        "format": "json",
        "sort": "LastUpdatePostDate:desc",
    }
    response = requests.get(CTG_BASE, params=params, timeout=30)
    response.raise_for_status()
    return response.json().get("studies", [])


def extract_trial(study):
    protocol = study.get("protocolSection", {})
    ident = protocol.get("identificationModule", {})
    status = protocol.get("statusModule", {})
    design = protocol.get("designModule", {})
    sponsor_module = protocol.get("sponsorCollaboratorsModule", {})
    conditions = protocol.get("conditionsModule", {})
    sponsor = sponsor_module.get("leadSponsor", {}).get("name", "")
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
        "Lead sponsor": sponsor,
        "Conditions": "; ".join(conditions.get("conditions", [])[:5]),
        "Trial link": f"https://clinicaltrials.gov/study/{nct}" if nct else "",
    }


def trial_sponsor_match(company, ticker, sponsor, aliases):
    candidates = [company] + aliases.get(ticker, [])
    sponsor_norm = normalize_name(sponsor)
    if not sponsor_norm:
        return False, "No lead sponsor listed"
    for candidate in candidates:
        candidate_norm = normalize_name(candidate)
        if candidate_norm and (
            candidate_norm in sponsor_norm or sponsor_norm in candidate_norm
        ):
            return True, f"Lead sponsor matches name/alias: {candidate}"
    # Deliberately do not assign a trial using fuzzy similarity alone.
    return False, "Sponsor not verified against company name/aliases"


def trials_for_company(company, ticker, aliases):
    if not company:
        return []
    queries = [f'"{company}"']
    queries.extend(f'"{alias}"' for alias in aliases.get(ticker, []) if alias.strip())
    seen = set()
    output = []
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
            matched, reason = trial_sponsor_match(
                company, ticker, trial.get("Lead sponsor"), aliases
            )
            # Keep possible leads visible, but never silently attribute them.
            trial["Ticker"] = ticker if matched else "Unverified lead"
            trial["Association"] = reason
            output.append(trial)
    return output


def analyze(ticker, cik_map, runway_target, aliases):
    row = {"Ticker": ticker}
    try:
        row.update({key: value for key, value in market_data(ticker).items() if value is not None})
    except Exception as error:
        row["Market data note"] = str(error)[:160]

    cik = cik_map.get(ticker)
    if not cik:
        row["SEC status"] = "No SEC CIK mapping found"
        return row, [], []

    row["CIK"] = cik
    try:
        facts = company_facts(cik)
        cash, cash_date, cash_tag = cash_and_date(facts)
        burn, burn_date, burn_tag = quarterly_burn(facts)
        row.update({
            "SEC cash USD": cash,
            "SEC cash date": cash_date,
            "Cash tag": cash_tag,
            "Quarterly operating cash flow USD": None if burn is None else -burn,
            "Cash-flow quarter end": burn_date,
            "Cash-flow tag": burn_tag,
        })
        if cash is not None and burn is not None and burn > 0:
            row["Estimated runway months"] = round(cash / burn * 3, 1)
            row["Runway basis"] = "Latest reported quarterly operating cash use; rough estimate"
        else:
            row["Estimated runway months"] = None
            row["Runway note"] = "Not calculated: missing quarterly cash-use data or no cash burn"
    except Exception as error:
        row["SEC facts note"] = str(error)[:160]

    filings = []
    try:
        filings = recent_sec_filings(submissions(cik), cik)
        forms = [item["Form"] for item in filings[:30]]
        row["Recent SEC filings"] = ", ".join(
            f'{item["Form"]} {item["Filed"]}' for item in filings[:10]
        )
        row["Registration/prospectus filing"] = any(
            form in forms for form in ("S-1", "S-3", "424B5")
        )
        row["Form 4 filed"] = "4" in forms
        alerts = []
        if row["Registration/prospectus filing"]:
            alerts.append("S-1/S-3/424B5: inspect offering, resale and warrant terms")
        if "8-K" in forms:
            alerts.append("8-K: inspect material events and financing updates")
        if row["Form 4 filed"]:
            alerts.append("Form 4: inspect transaction code; filing alone is not insider buying")
        row["SEC alerts"] = " | ".join(alerts) if alerts else "No matching recent filing-form alert"
        row["SEC status"] = "Retrieved"
    except Exception as error:
        row["SEC status"] = str(error)[:160]

    score, notes = 0, []
    market_cap = row.get("Market cap USD")
    runway = row.get("Estimated runway months")
    if market_cap is not None and market_cap <= 300_000_000:
        score += 2
        notes.append("Small-cap")
    if runway is not None and runway >= runway_target:
        score += 3
        notes.append("Estimated runway meets target")
    elif runway is not None and runway < 6:
        score -= 3
        notes.append("Short estimated runway")
    if row.get("Quarterly operating cash flow USD") is not None and row["Quarterly operating cash flow USD"] > 0:
        score += 1
        notes.append("Positive operating cash flow in selected quarter")
    if row.get("Registration/prospectus filing"):
        score -= 1
        notes.append("Recent registration/prospectus requires dilution review")
    row["Screen score"] = score
    row["Score notes"] = "; ".join(notes) if notes else "Insufficient verified inputs"

    company = row.get("Company")
    trials = trials_for_company(company, ticker, aliases)
    return row, filings, trials


st.markdown("### What V5 checks")
st.write(
    "Discovery uses exchange screener classifications. Financial data comes from SEC XBRL, "
    "market data from Yahoo Finance, and trials from ClinicalTrials.gov. Trial attribution "
    "requires a lead-sponsor name/alias match; unmatched records remain unverified leads."
)
st.info(
    "Important limitations: V5 does not automatically extract every warrant/ATM term, "
    "calculate fully diluted shares, confirm insider purchases, or verify FDA/PDUFA catalysts. "
    "Runway is a rough estimate based on one reported quarter."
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
                if item["Market cap USD"] is not None and low <= item["Market cap USD"] <= high
            ]
            eligible.sort(key=lambda item: item["Market cap USD"])
            tickers = [item["Ticker"] for item in eligible[:limit]]
            st.info(
                f"Found {len(discovered)} biotech/pharma-labelled candidates; "
                f"{len(tickers)} meet the market-cap filters."
            )
            if eligible:
                st.dataframe(pd.DataFrame(eligible[:limit]), use_container_width=True, hide_index=True)
        except Exception as error:
            tickers = []
            st.error(f"Discovery failed: {error}. Try 'Enter tickers' mode.")

    if not tickers:
        st.error(
            "No tickers selected. If using manual mode, enter symbols such as ICU, CRVO. "
            "If using discovery mode, widen the market-cap range or try again later."
        )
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
                "Screen score": 0,
            })
        progress.progress((index + 1) / len(tickers))
        time.sleep(0.12)

    status.empty()
    progress.empty()

    company_df = pd.DataFrame(rows)
    if "Screen score" in company_df.columns:
        company_df = company_df.sort_values(
            "Screen score", ascending=False, na_position="last"
        )

    st.subheader("1. Company ranking")
    st.caption("Screen score is a transparent research aid, not a return forecast. Missing data is not positive evidence.")
    st.dataframe(company_df, use_container_width=True, hide_index=True)
    st.download_button(
        "⬇️ Download company scan CSV",
        company_df.to_csv(index=False).encode("utf-8"),
        "biotech_scan_v5.csv",
        "text/csv",
    )

    st.subheader("2. SEC filings and dilution review")
    st.write(
        "Review warrants, ATM capacity, convertibles, resale shares, reverse splits "
        "and changes in shares outstanding. Filing type alone does not establish dilution."
    )
    if filing_rows:
        filing_df = pd.DataFrame(filing_rows)
        st.dataframe(
            filing_df,
            use_container_width=True,
            hide_index=True,
            column_config={"SEC link": st.column_config.LinkColumn("Open SEC filing")},
        )
        st.download_button(
            "⬇️ Download SEC filings CSV",
            filing_df.to_csv(index=False).encode("utf-8"),
            "biotech_sec_filings_v5.csv",
            "text/csv",
        )
    else:
        st.info("No SEC filing records returned.")

    st.subheader("3. Clinical-trial results")
    if trial_query.strip():
        try:
            general_studies = clinical_search(trial_query, 50)
            existing_ids = {item.get("NCT ID") for item in trial_rows}
            for study in general_studies:
                trial = extract_trial(study)
                if trial.get("NCT ID") and trial["NCT ID"] not in existing_ids:
                    trial["Ticker"] = "Unassigned general-search lead"
                    trial["Association"] = "General search result; not attributed to a scanned company"
                    trial_rows.append(trial)
                    existing_ids.add(trial["NCT ID"])
        except Exception as error:
            st.warning(f"Additional trial search failed: {error}")

    if trial_rows:
        trials_df = pd.DataFrame(trial_rows).drop_duplicates(subset=["NCT ID"], keep="first")
        st.dataframe(
            trials_df,
            use_container_width=True,
            hide_index=True,
            column_config={"Trial link": st.column_config.LinkColumn("ClinicalTrials.gov")},
        )
        st.download_button(
            "⬇️ Download trial leads CSV",
            trials_df.to_csv(index=False).encode("utf-8"),
            "biotech_trials_v5.csv",
            "text/csv",
        )
    else:
        st.info("No trial records returned. Try a broader search and verify on ClinicalTrials.gov.")

    st.subheader("4. Due-diligence checklist")
    checklist = [
        "Check SEC cash date, restricted cash and financing after the filing date.",
        "Compare several quarters of operating cash flow; one quarter may be unusual.",
        "Read 10-K, 10-Q, 8-K, S-1/S-3 and prospectus supplements for warrants, ATM and convertibles.",
        "For Form 4, verify transaction code, price, share count and open-market purchase status.",
        "Confirm trial sponsor, phase, enrollment, primary endpoint, status and estimated completion date.",
        "Verify FDA designations, decisions and any PDUFA date in official FDA/company sources.",
        "Separate paid product revenue from grants, collaborations, milestones and non-binding agreements.",
    ]
    for item in checklist:
        st.markdown(f"- [ ] {item}")

    st.subheader("5. What V5 does not verify automatically")
    st.markdown("""
    - Nasdaq classifications can miss biotech companies listed under another industry.
    - Market-cap and price data may be delayed or unavailable for some tickers.
    - Runway is an estimate using one quarterly operating cash-flow period and reported cash.
    - SEC filing rows are alerts; warrant/ATM terms and fully diluted shares require document review.
    - Form 4 is not necessarily a purchase; transaction codes must be checked.
    - Sponsor matching can miss subsidiaries, former names or licensing arrangements.
    - FDA catalyst dates and PDUFA dates are not automatically verified.
    """)
else:
    st.info("Choose a universe in the sidebar and press Run V5 scan.")
    st.markdown("**Suggested first test:**")
    st.code("ICU, CRVO")
    st.markdown(
        "**Workflow:** discover candidates → review cash/runway → inspect SEC dilution filings "
        "→ review linked trial records → shortlist for deeper research."
    )
