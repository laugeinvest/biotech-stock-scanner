"""
BIOTECH STOCK SCANNER V9 — INSTITUTIONAL RESEARCH EDITION
========================================================
A research workflow inspired by institutional biotech diligence.

Data sources:
- SEC EDGAR submissions + Company Facts (official public APIs)
- SEC filing archives (selected recent filing text, best-effort extraction)
- ClinicalTrials.gov API v2
- openFDA device PMA / 510(k) datasets (best-effort sponsor matching)
- Yahoo Finance via yfinance (market data; may be delayed/incomplete)
- Nasdaq screener (candidate discovery; may omit companies)

IMPORTANT:
This is not a hedge-fund system, investment advice, or a return predictor.
Automated filing extraction is a triage aid. Verify source filings manually.
Never interpret a high evidence score as a probability of clinical success.
"""

import re
import time
import math
import json
import logging
from datetime import date, datetime
from typing import Optional, Dict, List, Tuple

import pandas as pd
import requests
import streamlit as st
import yfinance as yf
from bs4 import BeautifulSoup

# ----------------------------- APP CONFIG -----------------------------

st.set_page_config(
    page_title="Biotech Stock Scanner V9",
    page_icon="🧬",
    layout="wide",
)
st.title("🧬 Biotech Stock Scanner V9")
st.caption(
    "Institutional-style biotech diligence • clinical evidence • runway • "
    "capital structure • SEC filing intelligence • FDA/device checks • valuation scenarios"
)
st.warning(
    "Research tool only — not investment advice. V9 does not predict clinical success "
    "or guarantee returns. Automated extraction can miss legal terms; inspect primary filings."
)

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{}.json"
SEC_FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{}.json"
SEC_ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{}/{}/{}"
CTG_BASE = "https://clinicaltrials.gov/api/v2/studies"
OPENFDA_PMA = "https://api.fda.gov/device/pma.json"
OPENFDA_510K = "https://api.fda.gov/device/510k.json"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("biotech_v9")


# ----------------------------- HELPERS -----------------------------

def clean_ticker(value):
    return str(value or "").strip().upper().replace("$", "")


def normalize_name(value):
    value = str(value or "").lower()
    value = re.sub(
        r"\b(incorporated|inc|corporation|corp|company|co|limited|ltd|plc|llc|holdings|holding|"
        r"therapeutics|pharmaceuticals|pharma|medical|technologies|technology)\b",
        " ",
        value,
    )
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def name_matches(candidate, text):
    a, b = normalize_name(candidate), normalize_name(text)
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    # Require at least two meaningful tokens for a safer partial match.
    at = [x for x in a.split() if len(x) >= 4]
    bt = set(b.split())
    return len(at) >= 2 and sum(x in bt for x in at) >= min(2, len(at))


def as_float(value):
    try:
        if value is None or pd.isna(value):
            return None
        return float(value)
    except Exception:
        return None


def fmt_money(value):
    value = as_float(value)
    if value is None:
        return "N/A"
    sign = "-" if value < 0 else ""
    value = abs(value)
    if value >= 1e9:
        return f"{sign}${value / 1e9:.2f}B"
    if value >= 1e6:
        return f"{sign}${value / 1e6:.1f}M"
    return f"{sign}${value:,.0f}"


def safe_date(value):
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def parse_aliases(raw):
    result = {}
    for line in raw.splitlines():
        if ":" not in line:
            continue
        ticker, aliases = line.split(":", 1)
        ticker = clean_ticker(ticker)
        if ticker:
            result[ticker] = [x.strip() for x in aliases.split(";") if x.strip()]
    return result


def get_json(url, headers=None, params=None, timeout=30):
    response = requests.get(url, headers=headers, params=params, timeout=timeout)
    response.raise_for_status()
    return response.json()


def sec_get(url, headers, timeout=30):
    # SEC fair-access policy: identify the application and contact email.
    response = requests.get(url, headers=headers, timeout=timeout)
    response.raise_for_status()
    return response


# ----------------------------- SIDEBAR -----------------------------

with st.sidebar:
    st.header("V9 scan settings")
    universe = st.radio(
        "Universe",
        ["Enter tickers", "Discover listed biotech candidates"],
    )
    tickers_text = st.text_area("Tickers", "ICU, CRVO")
    aliases_text = st.text_area(
        "Company / sponsor / former-name aliases",
        "ICU: SeaStar Medical; SeaStar Medical Holding; Cytopheretic Device\n"
        "CRVO: CervoMed; Diffusion Pharmaceuticals",
        help="One line per ticker: TICKER: alias 1; alias 2",
    )
    min_cap_m = st.number_input("Minimum market cap (USD millions)", 0, 5000, 5, 5)
    max_cap_m = st.number_input("Maximum market cap (USD millions)", 1, 100000, 1500, 25)
    max_candidates = st.slider("Maximum discovery candidates", 10, 200, 50, 5)
    runway_target = st.number_input("Preferred cash runway (months)", 0, 60, 18)
    lookback_filings = st.slider("Recent SEC filings to inspect per company", 5, 40, 15)
    trial_query = st.text_input("General trial discovery query", "biotechnology OR medical device")
    sec_email = st.text_input("SEC contact email", "", placeholder="you@example.com")
    fetch_filing_text = st.checkbox("Download selected SEC filing text for keyword triage", True)
    dilution_override = st.selectbox(
        "Manual capital-structure review (only after reading filings)",
        [
            "Not reviewed",
            "Low: instruments reconciled; limited overhang",
            "Moderate: material but quantifiable overhang",
            "High: substantial or toxic potential dilution",
            "Critical: financing overhang may dominate equity",
        ],
    )
    run_scan = st.button("🚀 Run V9 institutional scan", type="primary", use_container_width=True)

if not sec_email or "@" not in sec_email or "." not in sec_email.split("@")[-1]:
    st.info("Enter a valid contact email in the sidebar. SEC automated requests require an identifying User-Agent.")
    st.stop()

SEC_HEADERS = {
    "User-Agent": f"BiotechStockScannerV9/9.0 research-contact {sec_email.strip()}",
    "Accept-Encoding": "gzip, deflate",
    "Host": "www.sec.gov",
}
DATA_HEADERS = {
    "User-Agent": f"BiotechStockScannerV9/9.0 {sec_email.strip()}",
    "Accept": "application/json",
}
ALIASES = parse_aliases(aliases_text)


# ----------------------------- CACHED DATA SOURCES -----------------------------

@st.cache_data(ttl=3600, show_spinner=False)
def sec_ticker_map(email):
    headers = {"User-Agent": f"BiotechStockScannerV9/9.0 {email}"}
    data = get_json(SEC_TICKERS_URL, headers=headers)
    return {
        clean_ticker(v.get("ticker")): str(v.get("cik_str")).zfill(10)
        for v in data.values()
        if v.get("ticker") and v.get("cik_str") is not None
    }


@st.cache_data(ttl=1800, show_spinner=False)
def discover_biotech():
    params = {
        "tableonly": "true",
        "limit": "5000",
        "offset": "0",
        "exchange": "nasdaq,nyse",
    }
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://www.nasdaq.com",
        "Referer": "https://www.nasdaq.com/",
    }
    data = get_json("https://api.nasdaq.com/api/screener/stocks", headers=headers, params=params, timeout=40)
    rows = data.get("data", {}).get("data", []) or []
    output = []
    for item in rows:
        label = " ".join(str(item.get(k, "") or "") for k in ("sector", "industry", "name")).lower()
        if item.get("symbol") and any(
            x in label for x in ("biotech", "biotechnology", "biopharmaceutical", "pharmaceutical")
        ):
            cap = item.get("marketCap")
            try:
                cap = float(str(cap).replace("$", "").replace(",", "")) if cap else None
            except Exception:
                cap = None
            output.append({
                "Ticker": clean_ticker(item.get("symbol")),
                "Company": item.get("name"),
                "Sector": item.get("sector"),
                "Industry": item.get("industry"),
                "Market cap USD": cap,
            })
    return output


@st.cache_data(ttl=3600, show_spinner=False)
def company_facts(cik, email):
    headers = {"User-Agent": f"BiotechStockScannerV9/9.0 {email}"}
    return get_json(SEC_FACTS.format(cik), headers=headers)


@st.cache_data(ttl=1800, show_spinner=False)
def company_submissions(cik, email):
    headers = {"User-Agent": f"BiotechStockScannerV9/9.0 {email}"}
    return get_json(SEC_SUBMISSIONS.format(cik), headers=headers)


@st.cache_data(ttl=900, show_spinner=False)
def market_data(ticker):
    instrument = yf.Ticker(ticker)
    try:
        info = instrument.get_info()
    except Exception:
        info = {}
    price = None
    try:
        hist = instrument.history(period="5d", auto_adjust=False)
        if not hist.empty and "Close" in hist:
            close = hist["Close"].dropna()
            if not close.empty:
                price = float(close.iloc[-1])
    except Exception:
        pass
    return {
        "Company": info.get("shortName") or info.get("longName"),
        "Price USD": price,
        "Market cap USD": as_float(info.get("marketCap")),
        "Shares outstanding": as_float(info.get("sharesOutstanding")),
        "Enterprise value USD": as_float(info.get("enterpriseValue")),
        "Sector": info.get("sector"),
        "Industry": info.get("industry"),
        "52-week change": as_float(info.get("52WeekChange")),
        "Average volume": as_float(info.get("averageVolume")),
        "Currency": info.get("currency"),
    }


@st.cache_data(ttl=900, show_spinner=False)
def clinical_search(query, size=50):
    params = {
        "query.term": query,
        "pageSize": size,
        "format": "json",
        "sort": "LastUpdatePostDate:desc",
    }
    return get_json(CTG_BASE, headers=DATA_HEADERS, params=params, timeout=35).get("studies", [])


@st.cache_data(ttl=86400, show_spinner=False)
def openfda_search(endpoint, search_query, limit=20):
    return get_json(endpoint, params={"search": search_query, "limit": limit}, timeout=30).get("results", [])


@st.cache_data(ttl=1800, show_spinner=False)
def sec_filing_text(cik, accession, document, email):
    headers = {"User-Agent": f"BiotechStockScannerV9/9.0 {email}"}
    url = SEC_ARCHIVE.format(int(cik), accession.replace("-", ""), document)
    response = sec_get(url, headers=headers, timeout=35)
    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "ix:header"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    return url, text[:2_000_000]


# ----------------------------- SEC FINANCIALS -----------------------------

def get_fact_items(facts, tags):
    # Search all taxonomies: shares outstanding is commonly reported under DEI,
    # while cash-flow and balance-sheet facts are commonly under US-GAAP.
    taxonomies = facts.get("facts", {})
    for tag in tags:
        items = []
        for taxonomy_name, taxonomy in taxonomies.items():
            units = taxonomy.get(tag, {}).get("units", {})
            for unit, rows in units.items():
                for row in rows:
                    if row.get("end") and row.get("val") is not None:
                        items.append({
                            **row,
                            "_tag": tag,
                            "_unit": unit,
                            "_taxonomy": taxonomy_name,
                        })
        if items:
            return items
    return []


def latest_instant(facts, tags):
    items = [x for x in get_fact_items(facts, tags) if not x.get("start")]
    if not items:
        return None, None
    # Prefer latest end date, then latest filed date for that end date.
    items.sort(key=lambda x: (x.get("end", ""), x.get("filed", "")))
    item = items[-1]
    return as_float(item.get("val")), item.get("end")


def quarterly_series(facts, tags, max_periods=8):
    items = get_fact_items(facts, tags)
    out = []
    for item in items:
        if not item.get("start"):
            continue
        start, end = safe_date(item.get("start")), safe_date(item.get("end"))
        if not start or not end:
            continue
        days = (end - start).days
        if 70 <= days <= 110:
            out.append({
                "period_end": item["end"],
                "period_start": item["start"],
                "value": as_float(item["val"]),
                "filed": item.get("filed"),
                "tag": item.get("_tag"),
            })
    # Deduplicate by end date; use latest filed observation.
    dedup = {}
    for item in sorted(out, key=lambda x: x.get("filed") or ""):
        dedup[item["period_end"]] = item
    return sorted(dedup.values(), key=lambda x: x["period_end"])[-max_periods:]


def financial_snapshot(facts):
    cash, cash_date = latest_instant(facts, [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ])
    debt, debt_date = latest_instant(facts, [
        "LongTermDebtCurrent",
        "LongTermDebtAndFinanceLeaseObligationsCurrent",
    ])
    long_debt, long_debt_date = latest_instant(facts, [
        "LongTermDebtNoncurrent",
        "LongTermDebtAndFinanceLeaseObligationsNoncurrent",
    ])
    shares, shares_date = latest_instant(facts, [
        "EntityCommonStockSharesOutstanding",
    ])
    cfo = quarterly_series(facts, [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ], 8)
    capex = quarterly_series(facts, [
        "PaymentsToAcquirePropertyPlantAndEquipment",
    ], 8)

    # Keep cash-generating quarters in the average. Dropping them would
    # systematically overstate burn for companies with volatile cash flows.
    burn_values = [-x["value"] for x in cfo if x["value"] is not None]
    recent_burns = burn_values[-4:]
    avg_net_burn = sum(recent_burns) / len(recent_burns) if recent_burns else None
    avg_burn = max(0.0, avg_net_burn) if avg_net_burn is not None else None
    latest_burn = max(0.0, burn_values[-1]) if burn_values else None
    runway = cash / avg_burn * 3 if cash and avg_burn and avg_burn > 0 else None

    # A second runway estimate uses the latest quarter to expose volatility.
    latest_runway = cash / latest_burn * 3 if cash and latest_burn and latest_burn > 0 else None
    return {
        "SEC cash USD": cash,
        "SEC cash date": cash_date,
        "Current debt USD": debt,
        "Long-term debt USD": long_debt,
        "SEC shares outstanding": shares,
        "SEC shares date": shares_date,
        "Quarterly CFO history": cfo,
        "Quarterly capex history": capex,
        "Average quarterly cash burn USD": avg_burn,
        "Latest quarterly cash burn USD": latest_burn,
        "Estimated runway months": runway,
        "Latest-quarter runway months": latest_runway,
        "Net cash USD": (cash or 0) - (debt or 0) - (long_debt or 0) if cash is not None else None,
    }


# ----------------------------- SEC FILINGS / DILUTION TRIAGE -----------------------------

IMPORTANT_FORMS = {
    "10-K", "10-Q", "8-K", "S-1", "S-3", "424B3", "424B5",
    "DEF 14A", "3", "4", "5", "13D", "13G", "SC 13D", "SC 13G",
}
DILUTION_TERMS = [
    "at-the-market", "at the market", "sales agreement", "equity distribution agreement",
    "common stock purchase agreement", "securities purchase agreement", "warrant",
    "pre-funded warrant", "convertible note", "convertible promissory note",
    "preferred stock", "resale registration", "selling stockholders", "registered direct",
    "equity line", "purchase notice", "commitment shares", "cashless exercise",
    "beneficial ownership", "maximum aggregate offering price",
]


def recent_filings(submission, limit=20):
    recent = submission.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    output = []
    for i, form in enumerate(forms):
        if form not in IMPORTANT_FORMS:
            continue
        accession = recent.get("accessionNumber", [""])[i]
        document = recent.get("primaryDocument", [""])[i]
        output.append({
            "Form": form,
            "Filed": recent.get("filingDate", [""])[i],
            "Description": recent.get("primaryDocDescription", [""])[i],
            "Accession": accession,
            "Document": document,
            "SEC link": SEC_ARCHIVE.format(
                int(submission.get("cik", 0) or 0),
                accession.replace("-", ""),
                document,
            ) if accession and document and submission.get("cik") else "",
        })
        if len(output) >= limit:
            break
    return output


def filing_keyword_triage(filings, cik, email, enabled=True):
    results = []
    if not enabled:
        return results
    # Limit downloads to relevant filing types to avoid excessive requests.
    inspect_forms = {"S-1", "S-3", "424B3", "424B5", "8-K", "10-Q", "10-K", "DEF 14A"}
    for filing in filings:
        if filing["Form"] not in inspect_forms or not filing.get("Document"):
            continue
        try:
            url, body = sec_filing_text(
                cik, filing["Accession"], filing["Document"], email
            )
            found = []
            for term in DILUTION_TERMS:
                count = len(re.findall(re.escape(term), body, flags=re.I))
                if count:
                    found.append((term, count))
            if found:
                snippets = []
                for term, _ in found[:8]:
                    match = re.search(re.escape(term), body, flags=re.I)
                    if match:
                        lo, hi = max(0, match.start() - 180), min(len(body), match.end() + 260)
                        snippets.append(body[lo:hi])
                results.append({
                    "Form": filing["Form"],
                    "Filed": filing["Filed"],
                    "SEC link": url,
                    "Keyword hits": "; ".join(f"{t}: {n}" for t, n in found),
                    "Evidence snippets": " || ".join(snippets[:5]),
                    "Review status": "Human review required — keywords are not instrument quantities",
                })
            time.sleep(0.15)
        except Exception as exc:
            results.append({
                "Form": filing["Form"],
                "Filed": filing["Filed"],
                "SEC link": filing.get("SEC link", ""),
                "Keyword hits": "Extraction failed",
                "Evidence snippets": str(exc)[:250],
                "Review status": "Open filing manually",
            })
    return results


# ----------------------------- CLINICAL TRIALS -----------------------------

def extract_trial(study):
    p = study.get("protocolSection", {})
    ident = p.get("identificationModule", {})
    status = p.get("statusModule", {})
    design = p.get("designModule", {})
    sponsor = p.get("sponsorCollaboratorsModule", {})
    outcomes = p.get("outcomesModule", {})
    arms = p.get("armsInterventionsModule", {})
    contacts = p.get("contactsLocationsModule", {})
    results = study.get("hasResults", False)

    lead = sponsor.get("leadSponsor", {}).get("name", "")
    collaborators = [
        x.get("name", "") for x in sponsor.get("collaborators", []) if x.get("name")
    ]
    responsible = sponsor.get("responsibleParty", {}) or {}
    responsible_name = responsible.get("investigatorFullName") or responsible.get("investigatorTitle") or ""
    primary = " | ".join(
        x.get("measure", "") for x in (outcomes.get("primaryOutcomes", []) or [])[:4]
        if x.get("measure")
    )
    interventions = " | ".join(
        x.get("name", "") for x in (arms.get("interventions", []) or [])[:6]
        if x.get("name")
    )
    return {
        "NCT ID": ident.get("nctId", ""),
        "Title": ident.get("briefTitle", ""),
        "Official title": ident.get("officialTitle", ""),
        "Status": status.get("overallStatus", ""),
        "Phase": ", ".join(design.get("phases", []) or []) or "Not specified",
        "Study type": design.get("studyType", ""),
        "Enrollment": design.get("enrollmentInfo", {}).get("count"),
        "Enrollment type": design.get("enrollmentInfo", {}).get("type"),
        "Start date": status.get("startDateStruct", {}).get("date"),
        "Primary completion": status.get("primaryCompletionDateStruct", {}).get("date"),
        "Study completion": status.get("completionDateStruct", {}).get("date"),
        "Last update": status.get("studyLastUpdatePostDateStruct", {}).get("date")
                       or status.get("studyFirstPostDateStruct", {}).get("date"),
        "Lead sponsor": lead,
        "Collaborators": "; ".join(collaborators),
        "Responsible party": responsible_name,
        "Primary outcome": primary,
        "Interventions": interventions,
        "Has posted results": bool(results),
        "Trial link": f"https://clinicaltrials.gov/study/{ident.get('nctId')}" if ident.get("nctId") else "",
    }


def trial_company_match(trial, company, ticker, aliases):
    fields = [
        trial.get("Lead sponsor", ""),
        trial.get("Collaborators", ""),
        trial.get("Responsible party", ""),
    ]
    candidates = [company] + aliases.get(ticker, [])
    for candidate in candidates:
        for field in fields:
            if name_matches(candidate, field):
                return "Verified organization match", candidate
    # Keep unverified records visible; never award score for a loose disease-only match.
    return "Unverified lead — not scored", ""


def trials_for_company(company, ticker, aliases):
    if not company:
        return []
    queries = [f'"{company}"']
    queries += [f'"{x}"' for x in aliases.get(ticker, [])]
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
            match, matched_name = trial_company_match(trial, company, ticker, aliases)
            trial["Ticker"] = ticker if match.startswith("Verified") else "Unverified lead"
            trial["Association"] = match
            trial["Matched alias"] = matched_name
            output.append(trial)
    return output


# ----------------------------- FDA DEVICE INTELLIGENCE -----------------------------

def fda_device_search(company, aliases):
    names = [company] + aliases
    rows = []
    for name in [x for x in names if x]:
        # openFDA syntax uses quoted exact phrase; failures are non-fatal.
        safe = name.replace('"', "")
        for label, endpoint, field in [
            ("PMA", OPENFDA_PMA, "applicant"),
            ("510(k)", OPENFDA_510K, "applicant"),
        ]:
            try:
                results = openfda_search(endpoint, f'{field}:"{safe}"', 10)
                for item in results:
                    rows.append({
                        "Type": label,
                        "Search name": name,
                        "Applicant": item.get("applicant"),
                        "Device name": item.get("trade_name") or item.get("device_name"),
                        "Decision date": item.get("decision_date") or item.get("decision_date"),
                        "Number": item.get("pma_number") or item.get("k_number"),
                        "Decision": item.get("decision_code") or item.get("decision_description"),
                        "Source": "openFDA",
                    })
            except Exception:
                continue
    # Remove exact duplicate records.
    unique = {}
    for row in rows:
        key = (row.get("Type"), row.get("Number"), row.get("Applicant"), row.get("Device name"))
        unique[key] = row
    return list(unique.values())


# ----------------------------- SCORING -----------------------------

DILUTION_POINTS = {
    "Not reviewed": 7,
    "Low: instruments reconciled; limited overhang": 19,
    "Moderate: material but quantifiable overhang": 13,
    "High: substantial or toxic potential dilution": 5,
    "Critical: financing overhang may dominate equity": 0,
}


def score_company(row, trials, fda_rows, runway_target, dilution_choice):
    """
    Evidence-quality score, not expected return.
    Clinical 25 | Financial resilience 20 | Capital structure 20 |
    Catalysts 15 | Regulatory evidence 10 | Data quality 10 = 100.
    """
    parts, positives, risks, missing = {}, [], [], []
    ticker = row.get("Ticker")

    verified = [
        t for t in trials
        if t.get("Ticker") == ticker and t.get("Association", "").startswith("Verified")
    ]
    active_status = {
        "RECRUITING", "ACTIVE_NOT_RECRUITING", "NOT_YET_RECRUITING",
        "ENROLLING_BY_INVITATION",
    }
    active = [t for t in verified if t.get("Status") in active_status]
    phases = [str(t.get("Phase", "")).upper() for t in active]

    # 1) Clinical evidence / 25
    clinical = 0
    if any("PHASE 3" in p for p in phases):
        clinical += 14
        positives.append("Verified active Phase 3 trial")
    elif any("PHASE 2" in p for p in phases):
        clinical += 10
        positives.append("Verified active Phase 2 trial")
    elif any("PHASE 1" in p for p in phases):
        clinical += 6
        positives.append("Verified active Phase 1 trial")
    elif verified:
        clinical += 2
        risks.append("Verified trials found, but no active Phase 1–3 trial")
    else:
        missing.append("No trial with verified company sponsor/collaborator match")

    max_enrollment = max([as_float(t.get("Enrollment")) or 0 for t in active], default=0)
    if max_enrollment >= 300:
        clinical += 4
    elif max_enrollment >= 100:
        clinical += 3
    elif max_enrollment >= 40:
        clinical += 2
    if any(t.get("Has posted results") for t in verified):
        clinical += 4
        positives.append("At least one matched study has posted results — results still require efficacy review")
    if active:
        clinical += 3
        positives.append("At least one matched trial is active/recruiting")
    if len(verified) >= 2:
        clinical += 2
    parts["Clinical evidence / 25"] = min(clinical, 25)

    # 2) Financial resilience / 20
    financial = 0
    cash = row.get("SEC cash USD")
    runway = row.get("Estimated runway months")
    latest_runway = row.get("Latest-quarter runway months")
    if cash is not None and cash > 0:
        financial += 4
        positives.append(f"SEC-reported cash: {fmt_money(cash)} (as of {row.get('SEC cash date')})")
    else:
        missing.append("SEC cash balance missing/non-positive")
    if runway is not None:
        if runway >= max(24, runway_target):
            financial += 10
            positives.append(f"Multi-quarter average estimated runway: {runway:.1f} months")
        elif runway >= runway_target:
            financial += 7
            positives.append(f"Estimated runway meets target: {runway:.1f} months")
        elif runway >= 9:
            financial += 4
            risks.append(f"Limited estimated runway: {runway:.1f} months")
        else:
            financial += 1
            risks.append(f"Short estimated runway: {runway:.1f} months")
    else:
        missing.append("Runway not calculable from reported cash flow")
    if latest_runway is not None and runway is not None and abs(latest_runway - runway) > 9:
        risks.append("Latest-quarter burn differs materially from multi-quarter average")
    net_cash = row.get("Net cash USD")
    if net_cash is not None and net_cash > 0:
        financial += 3
    if row.get("Average quarterly cash burn USD") in (0, None):
        risks.append("Cash burn may be zero, missing or obscured by reporting classification")
    parts["Financial resilience / 20"] = min(financial, 20)

    # 3) Capital structure / 20
    capital = DILUTION_POINTS.get(dilution_choice, 7)
    forms = set(row.get("_recent_forms", []))
    if {"S-1", "S-3", "424B3", "424B5"} & forms:
        capital -= 3
        risks.append("Recent registration/prospectus: inspect resale, ATM and warrant capacity")
    if "8-K" in forms:
        risks.append("Recent 8-K requires review for financing, commercial and material events")
    if row.get("SEC shares outstanding") and row.get("Shares outstanding"):
        sec_shares = row["SEC shares outstanding"]
        yf_shares = row["Shares outstanding"]
        if sec_shares > 0 and yf_shares > 0:
            ratio = max(sec_shares, yf_shares) / min(sec_shares, yf_shares)
            if ratio <= 1.25:
                capital += 2
                positives.append("SEC and market-data share counts broadly reconcile")
            else:
                risks.append("SEC and market-data share counts differ materially; reconcile dates/classes")
    else:
        missing.append("Share-count cross-check unavailable")
    risks.append("Automated text triage does not calculate a legally verified fully diluted share count")
    parts["Capital structure / 20"] = max(0, min(capital, 20))

    # 4) Catalyst visibility / 15
    catalyst = 0
    future = []
    today = date.today()
    for t in active:
        d = safe_date(t.get("Primary completion"))
        if d and d >= today:
            future.append(d)
    if future:
        nearest = min(future)
        months = (nearest.year - today.year) * 12 + nearest.month - today.month
        catalyst += 9 if months <= 12 else 6 if months <= 24 else 3
        row["Nearest registry primary completion"] = nearest.isoformat()
        positives.append(f"Registry lists a future primary completion date ({nearest.isoformat()})")
    elif verified:
        catalyst += 1
        risks.append("No future primary completion date found for matched trials")
    else:
        missing.append("No verified trial catalyst")
    recent_updates = [
        safe_date(t.get("Last update")) for t in verified if safe_date(t.get("Last update"))
    ]
    if recent_updates and (today - max(recent_updates)).days <= 365:
        catalyst += 3
        positives.append("Matched trial registry updated within the last 12 months")
    if any(t.get("Has posted results") for t in verified):
        catalyst += 3
    parts["Catalyst visibility / 15"] = min(catalyst, 15)

    # 5) Regulatory evidence / 10
    regulatory = 0
    if fda_rows:
        regulatory += min(7, 3 + len(fda_rows))
        positives.append("Potential FDA device database match found; verify sponsor/device identity")
    else:
        missing.append("No matching PMA/510(k) record found by automated sponsor-name search")
    if any("PMA" == x.get("Type") for x in fda_rows):
        regulatory += 3
    parts["Regulatory evidence / 10"] = min(regulatory, 10)

    # 6) Data quality / 10
    quality = 0
    if row.get("SEC status") == "Retrieved":
        quality += 3
    if row.get("SEC cash date"):
        quality += 2
    if row.get("Price USD") is not None and row.get("Market cap USD") is not None:
        quality += 2
    if verified:
        quality += 2
    if row.get("SEC shares outstanding"):
        quality += 1
    parts["Data quality / 10"] = min(quality, 10)

    total = sum(parts.values())
    # Hard caps prevent a high score from incomplete evidence.
    if row.get("SEC status") != "Retrieved":
        total = min(total, 59)
    if not verified:
        total = min(total, 64)
    if not row.get("SEC shares outstanding"):
        total = min(total, 84)
    if dilution_choice == "Not reviewed":
        total = min(total, 79)

    if total >= 90:
        rating = "90–100: exceptional verified evidence profile — rare, not low risk"
    elif total >= 80:
        rating = "80–89: very strong evidence profile; full diligence still required"
    elif total >= 70:
        rating = "70–79: promising evidence; material risks remain"
    elif total >= 55:
        rating = "55–69: mixed / speculative evidence"
    else:
        rating = "0–54: weak evidence or major unresolved risks"

    row["Evidence score / 100"] = int(total)
    row["Rating"] = rating
    row["Score breakdown"] = " | ".join(f"{k}: {v}" for k, v in parts.items())
    row["Positive evidence"] = "; ".join(positives) if positives else "No strong positive evidence verified"
    row["Key risks / missing data"] = "; ".join(dict.fromkeys(risks + missing)) or "No major automated flags; manual diligence remains essential"
    row["Score confidence"] = "High" if quality >= 8 and verified and row.get("SEC shares outstanding") else "Medium" if quality >= 5 else "Low"
    return row


# ----------------------------- COMPANY ANALYSIS -----------------------------

def analyze_company(ticker, cik_map, email, runway_target, dilution_choice, filing_limit, fetch_text):
    row = {"Ticker": ticker}
    try:
        row.update({k: v for k, v in market_data(ticker).items() if v is not None})
    except Exception as exc:
        row["Market data error"] = str(exc)[:200]

    cik = cik_map.get(ticker)
    if not cik:
        row["SEC status"] = "No SEC CIK mapping"
        return row, [], [], [], []

    row["CIK"] = cik
    try:
        facts = company_facts(cik, email)
        row.update(financial_snapshot(facts))
    except Exception as exc:
        row["SEC facts error"] = str(exc)[:200]

    filings = []
    try:
        submission = company_submissions(cik, email)
        # The submissions JSON does not always include a CIK property.
        submission["cik"] = str(int(cik))
        filings = recent_filings(submission, filing_limit)
        row["_recent_forms"] = [x["Form"] for x in filings]
        row["Recent SEC filings"] = "; ".join(
            f'{x["Form"]} {x["Filed"]}' for x in filings[:12]
        )
        row["SEC status"] = "Retrieved"
    except Exception as exc:
        row["SEC status"] = str(exc)[:200]
        row["_recent_forms"] = []

    company = row.get("Company")
    aliases = ALIASES.get(ticker, [])
    trials = trials_for_company(company, ticker, ALIASES)
    fda_rows = fda_device_search(company, aliases) if company else []
    filing_intel = filing_keyword_triage(filings, cik, email, fetch_text)
    row = score_company(row, trials, fda_rows, runway_target, dilution_choice)
    return row, filings, trials, fda_rows, filing_intel


# ----------------------------- VALUATION -----------------------------

def build_valuation(row, dilution_pct, revenue_at_scale, ev_sales_multiple, probability_discount):
    price = as_float(row.get("Price USD"))
    market_cap = as_float(row.get("Market cap USD"))
    shares = as_float(row.get("SEC shares outstanding")) or as_float(row.get("Shares outstanding"))
    if shares and dilution_pct >= 0:
        diluted_shares = shares * (1 + dilution_pct / 100)
    else:
        diluted_shares = None

    # Simple equity-value sensitivity: current market cap multiple, adjusted for dilution.
    scenarios = []
    if market_cap and diluted_shares and price:
        for multiple in (2, 3, 5, 10):
            target_equity = market_cap * multiple
            scenario_price = target_equity / diluted_shares
            scenarios.append({
                "Scenario": f"{multiple}x current market cap",
                "Target equity value USD": target_equity,
                "Estimated share price USD": scenario_price,
                "Return multiple vs current": scenario_price / price,
                "Assumed future dilution %": dilution_pct,
            })

    # Optional revenue-based terminal value. This is a user-input scenario, not a forecast.
    revenue_case = None
    if revenue_at_scale > 0 and ev_sales_multiple > 0 and diluted_shares and price:
        terminal_ev = revenue_at_scale * ev_sales_multiple
        net_cash = as_float(row.get("Net cash USD")) or 0
        terminal_equity = max(0, terminal_ev + net_cash)
        undiscounted_price = terminal_equity / diluted_shares
        discounted_price = undiscounted_price * (1 - probability_discount / 100)
        revenue_case = {
            "Revenue at scale USD": revenue_at_scale,
            "EV/Sales multiple": ev_sales_multiple,
            "Terminal EV USD": terminal_ev,
            "Net cash adjustment USD": net_cash,
            "Terminal equity value USD": terminal_equity,
            "Terminal share price USD": undiscounted_price,
            "Probability/risk haircut %": probability_discount,
            "Risk-adjusted scenario share price USD": discounted_price,
            "Risk-adjusted return multiple": discounted_price / price,
        }
    return scenarios, revenue_case


# ----------------------------- USER INTERFACE -----------------------------

with st.expander("V9 methodology and data limitations", expanded=False):
    st.markdown("""
    **Evidence score (0–100):** clinical evidence 25, financial resilience 20,
    capital structure 20, catalyst visibility 15, regulatory evidence 10 and data quality 10.

    **Important design rules**
    - Missing evidence is not positive evidence.
    - Clinical trial records are credited only after a sponsor/collaborator/responsible-party match.
    - Trial phase/status/completion dates are registry fields, not proof of efficacy or FDA timing.
    - SEC filing keyword hits are triage clues, not extracted warrant quantities or legal conclusions.
    - The manual dilution assessment is not independently verified by the software.
    - FDA sponsor-name search can miss subsidiaries, product names, historic legal entities or partners.
    - Market data from Yahoo Finance may be delayed or inconsistent with SEC reporting dates.
    - The 5x/10x calculations are sensitivities, not price targets or probability-weighted forecasts.
    """)

st.markdown("### V9 data sources")
st.write(
    "SEC EDGAR provides filing history and reported XBRL facts; ClinicalTrials.gov provides "
    "trial registry records; openFDA provides selected device PMA/510(k) records; Yahoo Finance "
    "and Nasdaq provide market/discovery data. Each source has different coverage and update timing."
)

if run_scan:
    if universe == "Enter tickers":
        tickers = list(dict.fromkeys(
            clean_ticker(x) for x in re.split(r"[,;\s]+", tickers_text) if clean_ticker(x)
        ))
    else:
        try:
            with st.spinner("Discovering listed biotech/pharma candidates..."):
                discovered = discover_biotech()
            low, high = min_cap_m * 1e6, max_cap_m * 1e6
            eligible = [
                x for x in discovered
                if x["Market cap USD"] is not None and low <= x["Market cap USD"] <= high
            ]
            eligible.sort(key=lambda x: x["Market cap USD"])
            tickers = [x["Ticker"] for x in eligible[:max_candidates]]
            st.info(f"Found {len(discovered)} labelled candidates; {len(tickers)} passed market-cap filters.")
            if eligible:
                st.dataframe(pd.DataFrame(eligible[:max_candidates]), use_container_width=True, hide_index=True)
        except Exception as exc:
            tickers = []
            st.error(f"Discovery failed: {exc}")

    if not tickers:
        st.error("No tickers selected. Enter symbols or widen discovery filters.")
        st.stop()

    try:
        with st.spinner("Loading SEC ticker/CIK map..."):
            cik_map = sec_ticker_map(sec_email.strip())
    except Exception as exc:
        cik_map = {}
        st.error(f"SEC ticker map unavailable: {exc}")

    company_rows, filing_rows, trial_rows, fda_rows, filing_intel_rows = [], [], [], [], []
    progress = st.progress(0)
    status = st.empty()

    for i, ticker in enumerate(tickers):
        status.write(f"Analyzing {ticker} ({i + 1}/{len(tickers)})")
        try:
            row, filings, trials, fda, filing_intel = analyze_company(
                ticker, cik_map, sec_email.strip(), runway_target,
                dilution_override, lookback_filings, fetch_filing_text
            )
            company_rows.append(row)
            filing_rows.extend([{"Ticker": ticker, **x} for x in filings])
            trial_rows.extend(trials)
            fda_rows.extend([{"Ticker": ticker, **x} for x in fda])
            filing_intel_rows.extend([{"Ticker": ticker, **x} for x in filing_intel])
        except Exception as exc:
            company_rows.append({
                "Ticker": ticker,
                "Evidence score / 100": 0,
                "Rating": "Scan error",
                "Scan error": str(exc)[:250],
            })
        progress.progress((i + 1) / len(tickers))
        time.sleep(0.2)

    status.empty()
    progress.empty()

    # General disease/trial discovery is intentionally not attributed to companies.
    if trial_query.strip():
        try:
            general = clinical_search(trial_query, 50)
            existing = {x.get("NCT ID") for x in trial_rows}
            for study in general:
                trial = extract_trial(study)
                if trial.get("NCT ID") and trial["NCT ID"] not in existing:
                    trial["Ticker"] = "Unassigned research lead"
                    trial["Association"] = "General search only — not attributed or scored"
                    trial_rows.append(trial)
                    existing.add(trial["NCT ID"])
        except Exception as exc:
            st.warning(f"General trial search failed: {exc}")

    company_df = pd.DataFrame(company_rows)
    if "Evidence score / 100" in company_df.columns:
        company_df = company_df.sort_values("Evidence score / 100", ascending=False)

    st.subheader("1. Institutional research ranking")
    st.caption("Evidence quality only — not probability of success, expected return, or a buy rating.")
    cols = [
        "Ticker", "Company", "Evidence score / 100", "Rating", "Score confidence",
        "Price USD", "Market cap USD", "SEC cash USD", "Estimated runway months",
        "SEC shares outstanding", "Nearest registry primary completion",
        "Positive evidence", "Key risks / missing data",
    ]
    shown = [x for x in cols if x in company_df.columns]
    st.dataframe(company_df[shown] if shown else company_df, use_container_width=True, hide_index=True)
    st.download_button(
        "⬇️ Download V9 company ranking CSV",
        company_df.to_csv(index=False).encode("utf-8"),
        "biotech_stock_scanner_v9_ranking.csv",
        "text/csv",
    )

    st.subheader("2. Individual institutional scorecards")
    for _, company in company_df.iterrows():
        ticker = company.get("Ticker", "Unknown")
        score = company.get("Evidence score / 100", 0)
        with st.expander(f"{ticker} — {score}/100 — {company.get('Rating', '')}"):
            st.write(f"**Company:** {company.get('Company', 'N/A')}")
            st.write(f"**Confidence:** {company.get('Score confidence', 'N/A')}")
            st.write(f"**Breakdown:** {company.get('Score breakdown', 'N/A')}")
            st.write(f"**Positive evidence:** {company.get('Positive evidence', 'N/A')}")
            st.write(f"**Risks / missing evidence:** {company.get('Key risks / missing data', 'N/A')}")
            st.write(
                f"**Cash:** {fmt_money(company.get('SEC cash USD'))} | "
                f"**Net cash:** {fmt_money(company.get('Net cash USD'))} | "
                f"**Runway (multi-quarter):** {company.get('Estimated runway months', 'N/A')} months | "
                f"**Latest quarter runway:** {company.get('Latest-quarter runway months', 'N/A')} months"
            )

    st.subheader("3. SEC filings and dilution intelligence")
    st.write(
        "The table identifies filings; the text-triage table flags capital-structure language. "
        "A keyword hit does not establish the number of warrants, remaining ATM capacity, "
        "exercise price, reset clause, or actual shares sold."
    )
    if filing_rows:
        fdf = pd.DataFrame(filing_rows)
        st.dataframe(
            fdf, use_container_width=True, hide_index=True,
            column_config={"SEC link": st.column_config.LinkColumn("Open SEC filing")},
        )
        st.download_button(
            "⬇️ Download SEC filing inventory",
            fdf.to_csv(index=False).encode("utf-8"),
            "biotech_v9_sec_filings.csv", "text/csv",
        )
    if filing_intel_rows:
        idf = pd.DataFrame(filing_intel_rows)
        st.dataframe(
            idf, use_container_width=True, hide_index=True,
            column_config={"SEC link": st.column_config.LinkColumn("Open source filing")},
        )
        st.download_button(
            "⬇️ Download SEC dilution keyword review",
            idf.to_csv(index=False).encode("utf-8"),
            "biotech_v9_sec_dilution_triage.csv", "text/csv",
        )
    else:
        st.info("No filing-text keyword hits returned, or text extraction was disabled.")

    st.subheader("4. Clinical pipeline")
    if trial_rows:
        tdf = pd.DataFrame(trial_rows).drop_duplicates(subset=["NCT ID"], keep="first")
        st.dataframe(
            tdf, use_container_width=True, hide_index=True,
            column_config={"Trial link": st.column_config.LinkColumn("Open ClinicalTrials.gov")},
        )
        st.download_button(
            "⬇️ Download clinical trial inventory",
            tdf.to_csv(index=False).encode("utf-8"),
            "biotech_v9_clinical_trials.csv", "text/csv",
        )
    else:
        st.info("No trial records found.")

    st.subheader("5. FDA medical-device records")
    if fda_rows:
        fdfda = pd.DataFrame(fda_rows)
        st.dataframe(fdfda, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇️ Download FDA device matches",
            fdfda.to_csv(index=False).encode("utf-8"),
            "biotech_v9_fda_device_matches.csv", "text/csv",
        )
    else:
        st.info("No automated PMA/510(k) sponsor-name matches found. This does not prove no FDA interaction exists.")

    st.subheader("6. 2x / 3x / 5x / 10x valuation sensitivity")
    st.caption("Simple market-cap sensitivity adjusted for assumed future dilution. This is not a target-price forecast.")
    dilution_pct = st.slider("Assumed future share dilution (%)", 0, 200, 30, 5)
    st.markdown("**Optional revenue-based terminal scenario**")
    c1, c2, c3 = st.columns(3)
    with c1:
        revenue_m = st.number_input("Annual revenue at scale (USD millions)", 0.0, 10000.0, 100.0, 10.0)
    with c2:
        ev_sales = st.number_input("Terminal EV / Sales multiple", 0.0, 50.0, 5.0, 0.5)
    with c3:
        risk_haircut = st.slider("Clinical / execution risk haircut (%)", 0, 95, 50, 5)

    valuation_rows = []
    for _, company in company_df.iterrows():
        scenarios, revenue_case = build_valuation(
            company, dilution_pct, revenue_m * 1e6, ev_sales, risk_haircut
        )
        for item in scenarios:
            valuation_rows.append({"Ticker": company.get("Ticker"), **item})
        if revenue_case:
            valuation_rows.append({"Ticker": company.get("Ticker"), "Scenario": "Revenue-based risk-adjusted", **revenue_case})
        with st.expander(f"{company.get('Ticker')} — valuation scenarios"):
            if scenarios:
                st.dataframe(pd.DataFrame(scenarios), use_container_width=True, hide_index=True)
            else:
                st.write("Insufficient price, market cap or share-count data for per-share scenarios.")
            if revenue_case:
                st.write(f"**Risk-adjusted scenario price:** ${revenue_case['Risk-adjusted scenario share price USD']:.2f}")
                st.write(f"**Risk-adjusted return multiple:** {revenue_case['Risk-adjusted return multiple']:.2f}x")
            else:
                st.write("Revenue case unavailable; provide valid share count and market price data.")
    if valuation_rows:
        vdf = pd.DataFrame(valuation_rows)
        st.download_button(
            "⬇️ Download valuation scenarios",
            vdf.to_csv(index=False).encode("utf-8"),
            "biotech_v9_valuation_scenarios.csv", "text/csv",
        )

    st.subheader("7. Professional diligence checklist")
    checklist = [
        "Reconcile basic shares outstanding to the latest 10-Q/10-K cover page and subsequent 8-Ks.",
        "Build a fully diluted cap table: each warrant series, strike, expiry, cashless terms, reset clauses and blockers.",
        "Reconcile ATM authorization, shares sold, gross proceeds, fees and remaining capacity.",
        "Identify resale registrations versus primary issuance; do not treat registered resale shares as automatically newly issued.",
        "Review convertible notes for conversion price, discounts, floors, caps, default interest and beneficial-ownership limits.",
        "Review all 4 quarters of cash flow, restricted cash, debt, accounts payable and subsequent financing.",
        "Read clinical protocols and results: primary endpoint, statistical plan, control arm, sample size, missing data and adverse events.",
        "Confirm trial sponsor, collaborators, responsible party, enrollment and registry update date.",
        "Verify FDA designation/approval/clearance from official FDA records; breakthrough designation is not marketing approval.",
        "Assess commercial evidence: paid revenue, gross margin, reimbursement, hospital adoption, repeat orders and customer concentration.",
        "Build bear/base/bull cases with explicit assumptions, fully diluted shares and probability-weighted outcomes.",
        "Check liquidity, bid-ask spread, daily dollar volume, short interest and potential reverse-split/listing risks.",
    ]
    for item in checklist:
        st.markdown(f"- [ ] {item}")

    st.subheader("8. Interpretation")
    st.markdown("""
    - **90–100:** rare, unusually complete evidence profile; still high biotech investment risk.
    - **80–89:** strong verified evidence; valuation and financing must still be attractive.
    - **70–79:** promising research profile with material open questions.
    - **55–69:** mixed or speculative evidence.
    - **Below 55:** weak evidence or major unresolved risks.

    A 5x or 10x outcome is not established by this score. It requires a defensible market,
    clinical probability, commercial adoption, realistic margins, financing plan and fully
    diluted share count. A micro-cap can have high upside and still be a poor investment.
    """)
else:
    st.info("Choose a universe, enter a valid SEC contact email, and press Run V9.")
    st.code("ICU, CRVO")
    st.markdown(
        "**Recommended workflow:** discover → verify trials → inspect SEC filings → "
        "reconcile capital structure → assess runway → verify regulatory status → "
        "build bear/base/bull valuation cases."
    )
