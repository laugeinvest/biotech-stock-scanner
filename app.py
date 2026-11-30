"""
BIOTECH STOCK SCANNER V10 — INSTITUTIONAL-STYLE DILIGENCE WORKBENCH
==================================================================
V10 focuses on auditability and preventing false precision.

Key changes from V9:
- No automatic choice between conflicting SEC and Yahoo share counts for valuation.
- User must select/enter the valuation share count and identify its source/date.
- Basic shares and potential dilution instruments are shown separately.
- Warrants, pre-funded warrants, options, convertibles and ATM capacity can be
  entered in a transparent manual cap-table worksheet.
- Revenue scenarios show enterprise value, net cash adjustment, equity value,
  diluted shares, share price, and explicit probability weighting.
- Clinical "has results" is not treated as positive efficacy evidence.
- FDA database matches are displayed as leads and do not award regulatory points.
- Scores are evidence completeness indicators, not probabilities or buy ratings.
- Missing data is visible; no hidden default clean-capital-structure assumption.

Run:
    pip install streamlit pandas requests yfinance beautifulsoup4
    streamlit run biotech_stock_scanner_v10.py

SEC fair-access: enter a real contact email in the sidebar.
"""

import re
import time
from datetime import date, datetime
from typing import Optional

import pandas as pd
import requests
import streamlit as st
import yfinance as yf
from bs4 import BeautifulSoup


# ---------------------------------------------------------------------
# APP CONFIG
# ---------------------------------------------------------------------

st.set_page_config(
    page_title="Biotech Stock Scanner V10",
    page_icon="🧬",
    layout="wide",
)

st.title("🧬 Biotech Stock Scanner V10")
st.caption(
    "Institutional-style diligence workbench • clinical pipeline • cash runway • "
    "SEC filing intelligence • cap-table reconciliation • scenario valuation"
)

st.warning(
    "Research tool only. Scores are not probabilities of success, buy ratings, "
    "price targets or return forecasts. Automated extraction is incomplete. "
    "Verify every material conclusion against primary documents."
)

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{}.json"
SEC_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{}.json"
SEC_ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{}/{}/{}"
CTG_URL = "https://clinicaltrials.gov/api/v2/studies"
OPENFDA_PMA_URL = "https://api.fda.gov/device/pma.json"
OPENFDA_510K_URL = "https://api.fda.gov/device/510k.json"

# ---------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------

def ticker_clean(value):
    return str(value or "").strip().upper().replace("$", "")


def as_float(value):
    try:
        if value is None or pd.isna(value):
            return None
        return float(value)
    except Exception:
        return None


def safe_date(value):
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def money(value):
    value = as_float(value)
    if value is None:
        return "N/A"
    sign = "-" if value < 0 else ""
    value = abs(value)
    if value >= 1e9:
        return f"{sign}${value / 1e9:.2f}B"
    if value >= 1e6:
        return f"{sign}${value / 1e6:.2f}M"
    return f"{sign}${value:,.0f}"


def normalize_name(value):
    value = str(value or "").lower()
    value = re.sub(
        r"\b(incorporated|inc|corporation|corp|company|co|limited|ltd|plc|llc|"
        r"holdings|holding)\b",
        " ",
        value,
    )
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def name_match(candidate, text):
    a, b = normalize_name(candidate), normalize_name(text)
    if not a or not b:
        return False
    if a == b or a in b or b in a:
        return True
    tokens = [x for x in a.split() if len(x) >= 4]
    b_tokens = set(b.split())
    return len(tokens) >= 2 and sum(x in b_tokens for x in tokens) >= 2


def parse_aliases(raw):
    aliases = {}
    for line in raw.splitlines():
        if ":" not in line:
            continue
        ticker, names = line.split(":", 1)
        ticker = ticker_clean(ticker)
        if ticker:
            aliases[ticker] = [x.strip() for x in names.split(";") if x.strip()]
    return aliases


def request_json(url, headers=None, params=None, timeout=30):
    response = requests.get(url, headers=headers, params=params, timeout=timeout)
    response.raise_for_status()
    return response.json()


def sec_headers(email):
    return {
        "User-Agent": f"BiotechScannerV10 research-contact {email}",
        "Accept-Encoding": "gzip, deflate",
    }


def dedupe_latest(items, key):
    chosen = {}
    for item in sorted(items, key=lambda x: x.get("filed") or ""):
        chosen[item.get(key)] = item
    return list(chosen.values())


# ---------------------------------------------------------------------
# SIDEBAR
# ---------------------------------------------------------------------

with st.sidebar:
    st.header("V10 scan settings")
    tickers_text = st.text_area("Tickers", "ICU, CRVO")
    aliases_text = st.text_area(
        "Company / sponsor aliases",
        "ICU: SeaStar Medical; SeaStar Medical Holding; Cytopheretic Device\n"
        "CRVO: CervoMed; Diffusion Pharmaceuticals",
        help="One ticker per line: TICKER: alias 1; alias 2",
    )
    sec_email = st.text_input("SEC contact email", "", placeholder="you@example.com")
    runway_target = st.number_input("Preferred runway (months)", 0, 60, 18)
    filing_limit = st.slider("SEC filings to inventory per company", 5, 40, 20)
    download_filing_text = st.checkbox("Download selected SEC filing text for keyword triage", True)
    dilution_review_choice = st.selectbox(
        "Manual capital-structure review",
        [
            "Not reviewed",
            "Low — manually reconciled",
            "Moderate — quantified overhang",
            "High — material overhang",
            "Critical — financing overhang dominates",
        ],
        help="Only change this after reconciling warrants, pre-funded warrants, ATM, convertibles and resale registrations in primary filings.",
    )
    run_scan = st.button("🚀 Run V10 scan", type="primary", use_container_width=True)

if not sec_email or "@" not in sec_email or "." not in sec_email.split("@")[-1]:
    st.info("Enter a valid contact email in the sidebar before running SEC requests.")
    st.stop()

ALIASES = parse_aliases(aliases_text)
SEC_HEADERS = sec_headers(sec_email.strip())
DATA_HEADERS = {"User-Agent": f"BiotechScannerV10 {sec_email.strip()}"}


# ---------------------------------------------------------------------
# CACHED DATA SOURCES
# ---------------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner=False)
def sec_ticker_map(email):
    data = request_json(
        SEC_TICKERS_URL,
        headers={"User-Agent": f"BiotechScannerV10 {email}"},
    )
    return {
        ticker_clean(x.get("ticker")): str(x.get("cik_str")).zfill(10)
        for x in data.values()
        if x.get("ticker") and x.get("cik_str") is not None
    }


@st.cache_data(ttl=3600, show_spinner=False)
def get_company_facts(cik, email):
    return request_json(
        SEC_FACTS_URL.format(cik),
        headers={"User-Agent": f"BiotechScannerV10 {email}"},
    )


@st.cache_data(ttl=1800, show_spinner=False)
def get_submissions(cik, email):
    return request_json(
        SEC_SUBMISSIONS_URL.format(cik),
        headers={"User-Agent": f"BiotechScannerV10 {email}"},
    )


@st.cache_data(ttl=900, show_spinner=False)
def get_market_data(ticker):
    instrument = yf.Ticker(ticker)
    try:
        info = instrument.get_info()
    except Exception:
        info = {}
    price = None
    try:
        hist = instrument.history(period="5d", auto_adjust=False)
        if not hist.empty and "Close" in hist:
            closes = hist["Close"].dropna()
            if not closes.empty:
                price = float(closes.iloc[-1])
    except Exception:
        pass
    return {
        "Company": info.get("shortName") or info.get("longName"),
        "Price USD": price,
        "Yahoo market cap USD": as_float(info.get("marketCap")),
        "Yahoo shares outstanding": as_float(info.get("sharesOutstanding")),
        "Enterprise value USD": as_float(info.get("enterpriseValue")),
        "Sector": info.get("sector"),
        "Industry": info.get("industry"),
        "Currency": info.get("currency"),
        "Average volume": as_float(info.get("averageVolume")),
    }


@st.cache_data(ttl=900, show_spinner=False)
def clinical_search(query, size=50):
    params = {
        "query.term": query,
        "pageSize": size,
        "format": "json",
        "sort": "LastUpdatePostDate:desc",
    }
    data = request_json(CTG_URL, headers=DATA_HEADERS, params=params, timeout=35)
    return data.get("studies", [])


@st.cache_data(ttl=86400, show_spinner=False)
def openfda_search(endpoint, query, limit=15):
    data = request_json(
        endpoint,
        params={"search": query, "limit": limit},
        timeout=30,
    )
    return data.get("results", [])


@st.cache_data(ttl=1800, show_spinner=False)
def filing_text(cik, accession, document, email):
    url = SEC_ARCHIVE_URL.format(
        int(cik), accession.replace("-", ""), document
    )
    response = requests.get(url, headers=sec_headers(email), timeout=35)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "ix:header"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    return url, text[:2_000_000]


# ---------------------------------------------------------------------
# SEC FACTS / FINANCIAL SNAPSHOT
# ---------------------------------------------------------------------

def fact_items(facts, tags):
    all_facts = facts.get("facts", {})
    for tag in tags:
        found = []
        for taxonomy, tax_data in all_facts.items():
            for unit, rows in tax_data.get(tag, {}).get("units", {}).items():
                for item in rows:
                    if item.get("end") and item.get("val") is not None:
                        found.append({
                            **item,
                            "_tag": tag,
                            "_unit": unit,
                            "_taxonomy": taxonomy,
                        })
        if found:
            return found
    return []


def latest_instant_fact(facts, tags):
    rows = [x for x in fact_items(facts, tags) if not x.get("start")]
    if not rows:
        return None, None, None
    rows.sort(key=lambda x: (x.get("end", ""), x.get("filed", "")))
    item = rows[-1]
    return as_float(item.get("val")), item.get("end"), item.get("filed")


def quarterly_facts(facts, tags, periods=8):
    rows = []
    for item in fact_items(facts, tags):
        if not item.get("start"):
            continue
        start, end = safe_date(item.get("start")), safe_date(item.get("end"))
        if not start or not end:
            continue
        days = (end - start).days
        if 70 <= days <= 110:
            rows.append({
                "Period start": item["start"],
                "Period end": item["end"],
                "Value USD": as_float(item.get("val")),
                "Filed": item.get("filed"),
                "Tag": item.get("_tag"),
                "Form": item.get("form"),
                "Fiscal period": item.get("fp"),
            })
    # Prefer the latest filing for each period end.
    out = {}
    for item in sorted(rows, key=lambda x: x.get("Filed") or ""):
        out[item["Period end"]] = item
    return sorted(out.values(), key=lambda x: x["Period end"])[-periods:]


def financial_snapshot(facts):
    cash, cash_date, cash_filed = latest_instant_fact(
        facts,
        [
            "CashAndCashEquivalentsAtCarryingValue",
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        ],
    )
    current_debt, _, _ = latest_instant_fact(
        facts,
        [
            "LongTermDebtCurrent",
            "LongTermDebtAndFinanceLeaseObligationsCurrent",
        ],
    )
    long_debt, _, _ = latest_instant_fact(
        facts,
        [
            "LongTermDebtNoncurrent",
            "LongTermDebtAndFinanceLeaseObligationsNoncurrent",
        ],
    )
    sec_shares, shares_date, shares_filed = latest_instant_fact(
        facts, ["EntityCommonStockSharesOutstanding"]
    )

    cfo = quarterly_facts(
        facts,
        [
            "NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        ],
        8,
    )
    burn_values = [
        -x["Value USD"] for x in cfo if x["Value USD"] is not None
    ]
    last_four = burn_values[-4:]
    avg_net_burn = sum(last_four) / len(last_four) if last_four else None
    avg_burn = max(0.0, avg_net_burn) if avg_net_burn is not None else None
    latest_burn = max(0.0, burn_values[-1]) if burn_values else None

    avg_runway = (
        cash / avg_burn * 3
        if cash is not None and avg_burn is not None and avg_burn > 0
        else None
    )
    latest_runway = (
        cash / latest_burn * 3
        if cash is not None and latest_burn is not None and latest_burn > 0
        else None
    )
    net_cash = (
        cash - (current_debt or 0) - (long_debt or 0)
        if cash is not None else None
    )

    return {
        "SEC cash USD": cash,
        "SEC cash date": cash_date,
        "SEC cash filed": cash_filed,
        "SEC current debt USD": current_debt,
        "SEC long-term debt USD": long_debt,
        "SEC shares outstanding": sec_shares,
        "SEC shares date": shares_date,
        "SEC shares filed": shares_filed,
        "Quarterly CFO": cfo,
        "Average quarterly cash burn USD": avg_burn,
        "Latest quarterly cash burn USD": latest_burn,
        "Estimated runway months": avg_runway,
        "Latest-quarter runway months": latest_runway,
        "Net cash USD": net_cash,
    }


# ---------------------------------------------------------------------
# SEC FILINGS / KEYWORD TRIAGE
# ---------------------------------------------------------------------

IMPORTANT_FORMS = {
    "10-K", "10-Q", "8-K", "S-1", "S-3", "424B3", "424B5",
    "DEF 14A", "3", "4", "5", "13D", "13G", "SC 13D", "SC 13G",
}
CAPITAL_TERMS = [
    "at-the-market", "at the market", "sales agreement",
    "equity distribution agreement", "common stock purchase agreement",
    "securities purchase agreement", "warrant", "pre-funded warrant",
    "convertible note", "convertible promissory note", "preferred stock",
    "resale registration", "selling stockholders", "registered direct",
    "equity line", "purchase notice", "commitment shares", "cashless exercise",
    "beneficial ownership", "maximum aggregate offering price",
    "conversion price", "exercise price", "reset price",
]


def get_recent_filings(submission, limit):
    recent = submission.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    output = []
    cik = submission.get("cik")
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
            "SEC link": (
                SEC_ARCHIVE_URL.format(
                    int(cik), accession.replace("-", ""), document
                )
                if cik and accession and document else ""
            ),
        })
        if len(output) >= limit:
            break
    return output


def filing_keyword_review(filings, cik, email, enabled):
    results = []
    if not enabled:
        return results
    inspect_forms = {"S-1", "S-3", "424B3", "424B5", "8-K", "10-Q", "10-K", "DEF 14A"}
    for filing in filings:
        if filing["Form"] not in inspect_forms or not filing.get("Document"):
            continue
        try:
            url, body = filing_text(
                cik, filing["Accession"], filing["Document"], email
            )
            hits = []
            snippets = []
            for term in CAPITAL_TERMS:
                matches = list(re.finditer(re.escape(term), body, flags=re.I))
                if matches:
                    hits.append(f"{term}: {len(matches)}")
                    m = matches[0]
                    snippets.append(body[max(0, m.start()-180):min(len(body), m.end()+300)])
            if hits:
                results.append({
                    "Form": filing["Form"],
                    "Filed": filing["Filed"],
                    "SEC link": url,
                    "Keyword hits": "; ".join(hits),
                    "Evidence snippets": " || ".join(snippets[:6]),
                    "Review status": "Triage only — human review required",
                })
            time.sleep(0.15)
        except Exception as exc:
            results.append({
                "Form": filing["Form"],
                "Filed": filing["Filed"],
                "SEC link": filing.get("SEC link", ""),
                "Keyword hits": "Extraction failed",
                "Evidence snippets": str(exc)[:250],
                "Review status": "Open the filing manually",
            })
    return results


# ---------------------------------------------------------------------
# CLINICAL TRIALS
# ---------------------------------------------------------------------

def extract_trial(study):
    p = study.get("protocolSection", {})
    ident = p.get("identificationModule", {})
    status = p.get("statusModule", {})
    design = p.get("designModule", {})
    sponsor = p.get("sponsorCollaboratorsModule", {})
    outcomes = p.get("outcomesModule", {})
    arms = p.get("armsInterventionsModule", {})
    results_section = study.get("resultsSection", {})

    lead = sponsor.get("leadSponsor", {}).get("name", "")
    collaborators = [
        x.get("name", "") for x in sponsor.get("collaborators", []) if x.get("name")
    ]
    responsible = sponsor.get("responsibleParty", {}) or {}
    responsible_name = (
        responsible.get("investigatorFullName")
        or responsible.get("investigatorTitle")
        or ""
    )
    primary = " | ".join(
        x.get("measure", "")
        for x in (outcomes.get("primaryOutcomes", []) or [])[:4]
        if x.get("measure")
    )
    interventions = " | ".join(
        x.get("name", "")
        for x in (arms.get("interventions", []) or [])[:6]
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
        "Last update": (
            status.get("studyLastUpdatePostDateStruct", {}).get("date")
            or status.get("studyFirstPostDateStruct", {}).get("date")
        ),
        "Lead sponsor": lead,
        "Collaborators": "; ".join(collaborators),
        "Responsible party": responsible_name,
        "Primary outcome": primary,
        "Interventions": interventions,
        "Has posted results": bool(study.get("hasResults")),
        "Results section present": bool(results_section),
        "Trial link": (
            f"https://clinicaltrials.gov/study/{ident.get('nctId')}"
            if ident.get("nctId") else ""
        ),
    }


def match_trial_company(trial, company, ticker, aliases):
    fields = [
        trial.get("Lead sponsor", ""),
        trial.get("Collaborators", ""),
        trial.get("Responsible party", ""),
    ]
    candidates = [company] + aliases.get(ticker, [])
    for candidate in [x for x in candidates if x]:
        for field in fields:
            if name_match(candidate, field):
                return True, candidate
    return False, ""


def trials_for_company(company, ticker, aliases):
    if not company:
        return []
    queries = [f'"{company}"'] + [
        f'"{x}"' for x in aliases.get(ticker, [])
    ]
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
            matched, alias = match_trial_company(trial, company, ticker, aliases)
            trial["Ticker"] = ticker if matched else "Unverified lead"
            trial["Association"] = "Verified organization-name match" if matched else "Unverified — not scored"
            trial["Matched alias"] = alias
            output.append(trial)
    return output


# ---------------------------------------------------------------------
# FDA DEVICE SEARCH — LEADS ONLY, NO AUTOMATIC SCORE
# ---------------------------------------------------------------------

def fda_device_leads(company, aliases):
    rows = []
    for name in [x for x in [company] + aliases if x]:
        safe = name.replace('"', "")
        for label, endpoint, field in [
            ("PMA", OPENFDA_PMA_URL, "applicant"),
            ("510(k)", OPENFDA_510K_URL, "applicant"),
        ]:
            try:
                results = openfda_search(endpoint, f'{field}:"{safe}"', 10)
                for item in results:
                    rows.append({
                        "Search alias": name,
                        "Type": label,
                        "Applicant": item.get("applicant"),
                        "Device": item.get("trade_name") or item.get("device_name"),
                        "Decision date": item.get("decision_date"),
                        "Number": item.get("pma_number") or item.get("k_number"),
                        "Decision": item.get("decision_code") or item.get("decision_description"),
                        "Identity verified": "No — manual check required",
                    })
            except Exception:
                pass
    unique = {}
    for row in rows:
        key = (row["Type"], row["Number"], row["Applicant"], row["Device"])
        unique[key] = row
    return list(unique.values())


# ---------------------------------------------------------------------
# EVIDENCE SCORE — COMPLETENESS, NOT CLINICAL PROBABILITY
# ---------------------------------------------------------------------

DILUTION_SCORE = {
    "Not reviewed": 5,
    "Low — manually reconciled": 18,
    "Moderate — quantified overhang": 12,
    "High — material overhang": 5,
    "Critical — financing overhang dominates": 0,
}


def score_company(row, trials, runway_target, dilution_choice):
    parts, positives, risks, missing = {}, [], [], []
    ticker = row.get("Ticker")

    verified = [
        x for x in trials
        if x.get("Ticker") == ticker
        and x.get("Association") == "Verified organization-name match"
    ]
    active_status = {
        "RECRUITING", "ACTIVE_NOT_RECRUITING",
        "NOT_YET_RECRUITING", "ENROLLING_BY_INVITATION",
    }
    active = [x for x in verified if x.get("Status") in active_status]
    phases = [str(x.get("Phase", "")).upper() for x in active]

    # Clinical evidence / 25. Posted results are not scored as positive.
    clinical = 0
    if any("PHASE 3" in x for x in phases):
        clinical += 14
        positives.append("At least one verified active Phase 3 registry record")
    elif any("PHASE 2" in x for x in phases):
        clinical += 10
        positives.append("At least one verified active Phase 2 registry record")
    elif any("PHASE 1" in x for x in phases):
        clinical += 6
        positives.append("At least one verified active Phase 1 registry record")
    elif verified:
        clinical += 2
        risks.append("Verified trial records found, but no active Phase 1–3 trial confirmed")
    else:
        missing.append("No verified sponsor/collaborator/responsible-party match")
    max_enrollment = max(
        [as_float(x.get("Enrollment")) or 0 for x in active],
        default=0,
    )
    if max_enrollment >= 300:
        clinical += 4
    elif max_enrollment >= 100:
        clinical += 3
    elif max_enrollment >= 40:
        clinical += 2
    if active:
        clinical += 3
    if len(verified) >= 2:
        clinical += 2
    if any(x.get("Has posted results") for x in verified):
        risks.append("A matched trial has posted results; efficacy and safety must be read, not inferred")
    parts["Clinical registry evidence / 25"] = min(clinical, 25)

    # Financial resilience / 20.
    financial = 0
    cash = row.get("SEC cash USD")
    runway = row.get("Estimated runway months")
    if cash is not None and cash > 0:
        financial += 4
        positives.append(f"Reported SEC cash balance: {money(cash)}")
    else:
        missing.append("SEC cash unavailable or non-positive")
    if runway is not None:
        if runway >= max(24, runway_target):
            financial += 10
            positives.append(f"Estimated multi-quarter runway: {runway:.1f} months")
        elif runway >= runway_target:
            financial += 7
        elif runway >= 9:
            financial += 4
            risks.append(f"Limited estimated runway: {runway:.1f} months")
        else:
            financial += 1
            risks.append(f"Short estimated runway: {runway:.1f} months")
    else:
        missing.append("Runway unavailable from selected SEC cash-flow facts")
    if row.get("Net cash USD") is not None and row["Net cash USD"] > 0:
        financial += 3
    if (
        row.get("Latest-quarter runway months") is not None
        and runway is not None
        and abs(row["Latest-quarter runway months"] - runway) > 9
    ):
        risks.append("Latest-quarter and multi-quarter runway estimates diverge materially")
    parts["Financial resilience / 20"] = min(financial, 20)

    # Capital structure / 20. Manual review remains essential.
    capital = DILUTION_SCORE.get(dilution_choice, 5)
    forms = set(row.get("_recent_forms", []))
    if {"S-1", "S-3", "424B3", "424B5"} & forms:
        capital -= 3
        risks.append("Recent registration/prospectus filing requires instrument-level review")
    if "8-K" in forms:
        risks.append("Recent 8-K should be read for financing and material events")
    if row.get("SEC shares outstanding") and row.get("Yahoo shares outstanding"):
        a = row["SEC shares outstanding"]
        b = row["Yahoo shares outstanding"]
        if a > 0 and b > 0:
            ratio = max(a, b) / min(a, b)
            if ratio <= 1.25:
                capital += 2
                positives.append("SEC and Yahoo share counts are within 25% (dates/classes still need checking)")
            else:
                risks.append("SEC and Yahoo share counts differ by more than 25%; reconcile dates/classes")
    else:
        missing.append("SEC/Yahoo share-count cross-check unavailable")
    risks.append("Automated keyword triage does not establish fully diluted shares or remaining ATM capacity")
    parts["Capital-structure evidence / 20"] = max(0, min(capital, 20))

    # Catalysts / 15. Registry dates are not guaranteed events.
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
        catalyst += 9 if months <= 12 else 6 if months <= 24 else 3
        row["Nearest registry primary completion"] = nearest.isoformat()
        positives.append(f"Registry lists a future primary-completion estimate: {nearest.isoformat()}")
    elif verified:
        catalyst += 1
        risks.append("No future primary-completion date found in matched trial records")
    else:
        missing.append("No verified trial catalyst date")
    updates = [
        safe_date(x.get("Last update"))
        for x in verified if safe_date(x.get("Last update"))
    ]
    if updates and (today - max(updates)).days <= 365:
        catalyst += 3
    parts["Catalyst visibility / 15"] = min(catalyst, 15)

    # Regulatory / 10: no points for fuzzy openFDA sponsor-name matches.
    regulatory = 0
    missing.append("FDA device identity/approval status requires manual primary-source verification")
    parts["Regulatory verification / 10"] = regulatory

    # Data quality / 10.
    quality = 0
    if row.get("SEC status") == "Retrieved":
        quality += 3
    if row.get("SEC cash date"):
        quality += 2
    if row.get("Price USD") is not None and row.get("Yahoo market cap USD") is not None:
        quality += 2
    if verified:
        quality += 2
    if row.get("SEC shares outstanding"):
        quality += 1
    parts["Data availability / 10"] = min(quality, 10)

    total = sum(parts.values())
    if row.get("SEC status") != "Retrieved":
        total = min(total, 59)
    if not verified:
        total = min(total, 64)
    if not row.get("SEC shares outstanding"):
        total = min(total, 84)
    if dilution_choice == "Not reviewed":
        total = min(total, 79)

    row["Evidence score / 100"] = int(total)
    row["Score breakdown"] = " | ".join(f"{k}: {v}" for k, v in parts.items())
    row["Positive evidence"] = "; ".join(positives) if positives else "No strong positive evidence verified"
    row["Key risks / missing data"] = "; ".join(dict.fromkeys(risks + missing))
    row["Score confidence"] = (
        "High" if quality >= 8 and verified and row.get("SEC shares outstanding")
        else "Medium" if quality >= 5
        else "Low"
    )
    return row


# ---------------------------------------------------------------------
# COMPANY ANALYSIS
# ---------------------------------------------------------------------

def analyze_company(ticker, cik_map, email, runway_target, dilution_choice, filing_limit, fetch_text):
    row = {"Ticker": ticker}
    try:
        row.update({k: v for k, v in get_market_data(ticker).items() if v is not None})
    except Exception as exc:
        row["Market data error"] = str(exc)[:200]

    cik = cik_map.get(ticker)
    if not cik:
        row["SEC status"] = "No SEC CIK mapping"
        return row, [], [], [], []

    row["CIK"] = cik
    try:
        facts = get_company_facts(cik, email)
        row.update(financial_snapshot(facts))
    except Exception as exc:
        row["SEC facts error"] = str(exc)[:200]

    filings = []
    try:
        submission = get_submissions(cik, email)
        submission["cik"] = str(int(cik))
        filings = get_recent_filings(submission, filing_limit)
        row["_recent_forms"] = [x["Form"] for x in filings]
        row["Recent SEC filings"] = "; ".join(
            f'{x["Form"]} {x["Filed"]}' for x in filings[:12]
        )
        row["SEC status"] = "Retrieved"
    except Exception as exc:
        row["SEC status"] = str(exc)[:200]
        row["_recent_forms"] = []

    company = row.get("Company")
    trials = trials_for_company(company, ticker, ALIASES) if company else []
    aliases = ALIASES.get(ticker, [])
    fda = fda_device_leads(company, aliases) if company else []
    filing_review = filing_keyword_review(filings, cik, email, fetch_text)
    row = score_company(row, trials, runway_target, dilution_choice)
    return row, filings, trials, fda, filing_review


# ---------------------------------------------------------------------
# CAP TABLE WORKSHEET
# ---------------------------------------------------------------------

def build_cap_table(
    basic_shares,
    warrants,
    prefunded,
    options,
    convertibles,
    atm_shares,
    other_shares,
):
    instruments = [
        ("Basic shares", basic_shares),
        ("Warrants", warrants),
        ("Pre-funded warrants", prefunded),
        ("Options/RSUs", options),
        ("Convertible shares (estimated)", convertibles),
        ("Potential ATM shares (user estimate)", atm_shares),
        ("Other potential shares", other_shares),
    ]
    rows = [
        {"Instrument": name, "Potential shares": max(0.0, float(value or 0))}
        for name, value in instruments
    ]
    df = pd.DataFrame(rows)
    total = df["Potential shares"].sum()
    return df, total


# ---------------------------------------------------------------------
# VALUATION FUNCTIONS
# ---------------------------------------------------------------------

def market_cap_scenarios(current_market_cap, basic_shares, diluted_shares, current_price):
    rows = []
    if not all([
        current_market_cap and current_market_cap > 0,
        basic_shares and basic_shares > 0,
        diluted_shares and diluted_shares > 0,
        current_price and current_price > 0,
    ]):
        return rows

    for multiple in (2, 3, 5, 10):
        target_equity = current_market_cap * multiple
        basic_price = target_equity / basic_shares
        diluted_price = target_equity / diluted_shares
        rows.append({
            "Scenario": f"{multiple}x current market cap",
            "Target equity value USD": target_equity,
            "Price on basic shares USD": basic_price,
            "Price on fully diluted shares USD": diluted_price,
            "Return on diluted shares": diluted_price / current_price,
        })
    return rows


def revenue_scenario(
    revenue,
    ev_sales,
    net_cash,
    diluted_shares,
    current_price,
    probability,
    years,
    annual_discount_rate,
):
    if not all([
        revenue is not None and revenue > 0,
        ev_sales is not None and ev_sales > 0,
        diluted_shares is not None and diluted_shares > 0,
        current_price is not None and current_price > 0,
    ]):
        return None

    terminal_ev = revenue * ev_sales
    terminal_equity = max(0.0, terminal_ev + (net_cash or 0.0))
    terminal_price = terminal_equity / diluted_shares
    discount_factor = (1 + annual_discount_rate / 100) ** max(0, years)
    present_value_price = terminal_price / discount_factor
    probability_weighted_price = present_value_price * probability / 100

    return {
        "Revenue at scale USD": revenue,
        "EV/Sales": ev_sales,
        "Terminal EV USD": terminal_ev,
        "Net cash/debt adjustment USD": net_cash or 0.0,
        "Terminal equity value USD": terminal_equity,
        "Fully diluted shares": diluted_shares,
        "Terminal price USD": terminal_price,
        "Years to scenario": years,
        "Annual discount rate %": annual_discount_rate,
        "Present-value price before probability weighting USD": present_value_price,
        "Scenario probability %": probability,
        "Probability-weighted value per share USD": probability_weighted_price,
        "Weighted value / current price": probability_weighted_price / current_price,
    }


# ---------------------------------------------------------------------
# METHODOLOGY
# ---------------------------------------------------------------------

with st.expander("V10 methodology and limitations", expanded=False):
    st.markdown("""
    **Evidence score:** clinical registry evidence 25, financial resilience 20,
    capital-structure evidence 20, catalyst visibility 15, regulatory verification 10,
    and data availability 10.

    **Important distinctions**
    - The score measures evidence availability/completeness, not the probability of success.
    - A posted trial result is not necessarily a positive result.
    - A registry completion date is not an FDA decision date.
    - FDA name-search matches are leads, not verified product approvals.
    - SEC keyword hits are not legal extraction of warrant/ATM quantities.
    - The cap-table worksheet requires user-entered instrument quantities and is only as
      accurate as the underlying filings and inputs.
    - Revenue, multiple, probability, timing and discount rate are scenario assumptions.
    - A probability-weighted scenario is not a statistically validated clinical probability.
    - Net cash uses selected SEC XBRL facts and may omit restricted cash, leases, debt nuances,
      subsequent financings, transaction costs and other claims.
    """)

st.markdown("### V10 source coverage")
st.write(
    "SEC EDGAR: company facts and filing inventory/text triage. "
    "ClinicalTrials.gov: registry fields. openFDA: selected PMA/510(k) search leads. "
    "Yahoo Finance: market price and market-data cross-check. "
    "Every source has coverage, timing and classification limitations."
)


# ---------------------------------------------------------------------
# RUN SCAN
# ---------------------------------------------------------------------

if run_scan:
    tickers = list(dict.fromkeys(
        ticker_clean(x)
        for x in re.split(r"[,;\s]+", tickers_text)
        if ticker_clean(x)
    ))
    if not tickers:
        st.error("Enter at least one ticker.")
        st.stop()

    try:
        with st.spinner("Loading SEC ticker/CIK map..."):
            cik_map = sec_ticker_map(sec_email.strip())
    except Exception as exc:
        cik_map = {}
        st.error(f"SEC ticker map unavailable: {exc}")

    company_rows, filing_rows, trial_rows, fda_rows, filing_review_rows = [], [], [], [], []
    progress = st.progress(0)
    status = st.empty()

    for i, ticker in enumerate(tickers):
        status.write(f"Analyzing {ticker} ({i+1}/{len(tickers)})")
        try:
            row, filings, trials, fda, filing_review = analyze_company(
                ticker,
                cik_map,
                sec_email.strip(),
                runway_target,
                dilution_choice=dilution_review_choice,
                filing_limit=filing_limit,
                fetch_text=download_filing_text,
            )
            company_rows.append(row)
            filing_rows.extend([{"Ticker": ticker, **x} for x in filings])
            trial_rows.extend(trials)
            fda_rows.extend([{"Ticker": ticker, **x} for x in fda])
            filing_review_rows.extend([{"Ticker": ticker, **x} for x in filing_review])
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

    company_df = pd.DataFrame(company_rows)
    if "Evidence score / 100" in company_df.columns:
        company_df = company_df.sort_values(
            "Evidence score / 100", ascending=False
        )

    st.session_state["v10_company_df"] = company_df
    st.session_state["v10_filing_rows"] = filing_rows
    st.session_state["v10_trial_rows"] = trial_rows
    st.session_state["v10_fda_rows"] = fda_rows
    st.session_state["v10_filing_review_rows"] = filing_review_rows


# ---------------------------------------------------------------------
# DISPLAY RESULTS (PERSIST AFTER STREAMLIT WIDGET INTERACTIONS)
# ---------------------------------------------------------------------

if "v10_company_df" in st.session_state:
    company_df = st.session_state["v10_company_df"]
    filing_rows = st.session_state.get("v10_filing_rows", [])
    trial_rows = st.session_state.get("v10_trial_rows", [])
    fda_rows = st.session_state.get("v10_fda_rows", [])
    filing_review_rows = st.session_state.get("v10_filing_review_rows", [])

    st.subheader("1. Evidence ranking")
    st.caption("Evidence completeness only — not a success probability, expected return or buy rating.")
    preferred = [
        "Ticker", "Company", "Evidence score / 100", "Score confidence",
        "Price USD", "Yahoo market cap USD", "SEC cash USD",
        "Estimated runway months", "SEC shares outstanding",
        "SEC shares date", "Nearest registry primary completion",
        "Positive evidence", "Key risks / missing data",
    ]
    display = [x for x in preferred if x in company_df.columns]
    st.dataframe(
        company_df[display] if display else company_df,
        use_container_width=True,
        hide_index=True,
    )
    st.download_button(
        "⬇️ Download V10 company ranking CSV",
        company_df.to_csv(index=False).encode("utf-8"),
        "biotech_v10_company_ranking.csv",
        "text/csv",
    )

    st.subheader("2. Individual company scorecards")
    for _, company in company_df.iterrows():
        ticker = company.get("Ticker", "Unknown")
        score = company.get("Evidence score / 100", 0)
        with st.expander(f"{ticker} — {score}/100"):
            st.write(f"**Company:** {company.get('Company', 'N/A')}")
            st.write(f"**Confidence:** {company.get('Score confidence', 'N/A')}")
            st.write(f"**Breakdown:** {company.get('Score breakdown', 'N/A')}")
            st.write(f"**Positive evidence:** {company.get('Positive evidence', 'N/A')}")
            st.write(f"**Risks/missing data:** {company.get('Key risks / missing data', 'N/A')}")
            st.write(
                f"**Cash:** {money(company.get('SEC cash USD'))} | "
                f"**Net cash:** {money(company.get('Net cash USD'))} | "
                f"**Average runway:** {company.get('Estimated runway months', 'N/A')} months"
            )

    st.subheader("3. SEC filing inventory and dilution triage")
    if filing_rows:
        fdf = pd.DataFrame(filing_rows)
        st.dataframe(
            fdf,
            use_container_width=True,
            hide_index=True,
            column_config={"SEC link": st.column_config.LinkColumn("Open SEC filing")},
        )
        st.download_button(
            "⬇️ Download SEC filing inventory",
            fdf.to_csv(index=False).encode("utf-8"),
            "biotech_v10_sec_filings.csv",
            "text/csv",
        )
    if filing_review_rows:
        idf = pd.DataFrame(filing_review_rows)
        st.dataframe(
            idf,
            use_container_width=True,
            hide_index=True,
            column_config={"SEC link": st.column_config.LinkColumn("Open source filing")},
        )
        st.download_button(
            "⬇️ Download SEC keyword triage",
            idf.to_csv(index=False).encode("utf-8"),
            "biotech_v10_sec_keyword_triage.csv",
            "text/csv",
        )
    else:
        st.info("No keyword hits returned, or filing-text download was disabled.")

    st.subheader("4. Clinical pipeline")
    if trial_rows:
        tdf = pd.DataFrame(trial_rows).drop_duplicates(subset=["NCT ID"], keep="first")
        st.dataframe(
            tdf,
            use_container_width=True,
            hide_index=True,
            column_config={"Trial link": st.column_config.LinkColumn("ClinicalTrials.gov")},
        )
        st.download_button(
            "⬇️ Download clinical-trial inventory",
            tdf.to_csv(index=False).encode("utf-8"),
            "biotech_v10_clinical_trials.csv",
            "text/csv",
        )
    else:
        st.info("No trial records returned.")

    st.subheader("5. FDA device search leads")
    if fda_rows:
        fda_df = pd.DataFrame(fda_rows)
        st.dataframe(fda_df, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇️ Download FDA device leads",
            fda_df.to_csv(index=False).encode("utf-8"),
            "biotech_v10_fda_leads.csv",
            "text/csv",
        )
    else:
        st.info("No automated sponsor-name matches. This does not prove no FDA interaction exists.")

    # -------------------------------------------------------------
    # COMPANY SELECTOR AND AUDITABLE VALUATION INPUTS
    # -------------------------------------------------------------

    st.subheader("6. Auditable capital structure and valuation")
    company_options = [
        f"{r.get('Ticker')} — {r.get('Company') or 'Unknown'}"
        for _, r in company_df.iterrows()
    ]
    selected_label = st.selectbox("Select company for cap-table analysis", company_options)
    selected_ticker = selected_label.split(" — ", 1)[0]
    selected = company_df[company_df["Ticker"] == selected_ticker].iloc[0].to_dict()

    st.markdown("#### A. Market data and share-count reconciliation")
    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("Latest market price", money(selected.get("Price USD")))
        st.metric("Yahoo market cap", money(selected.get("Yahoo market cap USD")))
    with c2:
        st.metric("SEC shares outstanding", money(selected.get("SEC shares outstanding")))
        st.caption(f"SEC shares date: {selected.get('SEC shares date') or 'Unknown'}")
    with c3:
        st.metric("Yahoo shares outstanding", money(selected.get("Yahoo shares outstanding")))
        st.caption("Yahoo date/class may differ; do not assume reconciliation.")

    st.warning(
        "V10 does not silently select SEC or Yahoo shares for valuation. "
        "Choose the share count you have verified against the latest cover page, "
        "subsequent filings and share-class structure."
    )

    default_shares = as_float(selected.get("SEC shares outstanding")) or 1_000_000.0
    default_price = as_float(selected.get("Price USD")) or 0.0
    default_mcap = as_float(selected.get("Yahoo market cap USD")) or 0.0
    a, b, c = st.columns(3)
    with a:
        valuation_basic_shares = st.number_input(
            "Verified basic shares outstanding",
            min_value=1.0,
            value=float(default_shares),
            step=100_000.0,
            format="%.0f",
            help="Enter the current basic share count after checking latest filings.",
        )
    with b:
        valuation_share_source = st.selectbox(
            "Basic share-count source",
            [
                "SEC cover page / latest filing verified",
                "Company filing / 8-K verified",
                "Transfer agent / company presentation",
                "Yahoo Finance only — unverified",
                "Manual estimate — unverified",
            ],
        )
    with c:
        valuation_share_date = st.date_input("Share-count as-of date", value=date.today())

    st.markdown("#### B. Fully diluted cap-table worksheet")
    st.caption(
        "Enter incremental shares, not the total shares. Do not double-count instruments "
        "already included in the basic share count. For convertibles, enter the estimated "
        "shares at the relevant conversion assumptions."
    )
    x1, x2, x3 = st.columns(3)
    with x1:
        warrant_shares = st.number_input("Warrant shares", min_value=0.0, value=0.0, step=100_000.0, format="%.0f")
        prefunded_shares = st.number_input("Pre-funded warrant shares", min_value=0.0, value=0.0, step=100_000.0, format="%.0f")
        option_shares = st.number_input("Options / RSUs incremental shares", min_value=0.0, value=0.0, step=100_000.0, format="%.0f")
    with x2:
        convertible_shares = st.number_input("Convertible note shares (estimated)", min_value=0.0, value=0.0, step=100_000.0, format="%.0f")
        atm_shares = st.number_input("Remaining ATM shares (estimated)", min_value=0.0, value=0.0, step=100_000.0, format="%.0f")
        other_shares = st.number_input("Other incremental shares", min_value=0.0, value=0.0, step=100_000.0, format="%.0f")
    with x3:
        st.write("**Instrument review status**")
        cap_table_review = st.selectbox(
            "Cap-table verification",
            [
                "Not reconciled",
                "Partially reconciled",
                "Reconciled to primary filings",
            ],
        )
        st.caption("Record warrant strikes, expiry, cashless clauses, resets and ATM usage in the underlying filings.")

    cap_df, fully_diluted_shares = build_cap_table(
        valuation_basic_shares,
        warrant_shares,
        prefunded_shares,
        option_shares,
        convertible_shares,
        atm_shares,
        other_shares,
    )
    incremental = fully_diluted_shares - valuation_basic_shares
    dilution_vs_basic = (
        incremental / valuation_basic_shares * 100
        if valuation_basic_shares > 0 else 0
    )
    st.dataframe(cap_df, use_container_width=True, hide_index=True)
    k1, k2, k3 = st.columns(3)
    k1.metric("Fully diluted shares (worksheet)", f"{fully_diluted_shares:,.0f}")
    k2.metric("Incremental potential shares", f"{incremental:,.0f}")
    k3.metric("Potential dilution vs basic", f"{dilution_vs_basic:.1f}%")

    if cap_table_review != "Reconciled to primary filings":
        st.warning(
            "Cap table is not fully reconciled. Fully diluted valuation is a sensitivity "
            "based on your inputs, not a verified share count."
        )

    st.markdown("#### C. 2x / 3x / 5x / 10x market-cap sensitivities")
    market_cap_input = st.number_input(
        "Current equity market capitalization (USD)",
        min_value=0.0,
        value=float(default_mcap),
        step=1_000_000.0,
        format="%.0f",
        help="Use a current, verified market cap. This is equity value, not enterprise value.",
    )
    if default_price > 0:
        st.caption(f"Reference market price: ${default_price:.4f}")
    scenario_rows = market_cap_scenarios(
        market_cap_input,
        valuation_basic_shares,
        fully_diluted_shares,
        default_price,
    )
    if scenario_rows:
        sdf = pd.DataFrame(scenario_rows)
        st.dataframe(sdf, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇️ Download market-cap scenarios",
            sdf.to_csv(index=False).encode("utf-8"),
            "biotech_v10_market_cap_scenarios.csv",
            "text/csv",
        )
    else:
        st.info("Enter a valid current market cap, share count and market price.")

    st.markdown("#### D. Revenue-based bear / base / bull scenarios")
    st.caption(
        "Each case is a hypothetical terminal operating scenario. Probability and discount "
        "rate are explicit assumptions; probability-weighted values are not clinical forecasts."
    )
    net_cash_default = as_float(selected.get("Net cash USD")) or 0.0
    net_cash_input = st.number_input(
        "Net cash / (net debt) at valuation date (USD)",
        value=float(net_cash_default),
        step=1_000_000.0,
        format="%.0f",
        help="Manually adjust for subsequent financing, restricted cash, debt and other claims.",
    )
    years = st.slider("Years until revenue scenario", 1, 15, 5)
    discount_rate = st.slider("Annual discount rate (%)", 0, 40, 15)

    scenario_defaults = {
        "Bear": (10.0, 2.0, 10.0),
        "Base": (50.0, 4.0, 25.0),
        "Bull": (150.0, 6.0, 20.0),
    }
    revenue_cases = []
    cols = st.columns(3)
    for idx, case in enumerate(["Bear", "Base", "Bull"]):
        with cols[idx]:
            st.markdown(f"**{case} case**")
            rev_default, multiple_default, prob_default = scenario_defaults[case]
            rev_m = st.number_input(
                f"{case}: annual revenue (USD millions)",
                min_value=0.0,
                value=rev_default,
                step=5.0,
                key=f"v10_{case}_rev",
            )
            ev_sales = st.number_input(
                f"{case}: EV / Sales",
                min_value=0.0,
                value=multiple_default,
                step=0.5,
                key=f"v10_{case}_multiple",
            )
            probability = st.number_input(
                f"{case}: scenario probability (%)",
                min_value=0.0,
                max_value=100.0,
                value=prob_default,
                step=5.0,
                key=f"v10_{case}_prob",
            )
            result = revenue_scenario(
                revenue=rev_m * 1e6,
                ev_sales=ev_sales,
                net_cash=net_cash_input,
                diluted_shares=fully_diluted_shares,
                current_price=default_price,
                probability=probability,
                years=years,
                annual_discount_rate=discount_rate,
            )
            if result:
                revenue_cases.append({"Case": case, **result})
                st.metric(
                    f"{case}: probability-weighted value/share",
                    f"${result['Probability-weighted value per share USD']:.4f}",
                )

    total_probability = sum(
        scenario_defaults[x][2] for x in []
    )
    entered_probabilities = [
        st.session_state.get(f"v10_{case}_prob", scenario_defaults[case][2])
        for case in ["Bear", "Base", "Bull"]
    ]
    probability_sum = sum(entered_probabilities)
    st.write(f"**Sum of scenario probabilities:** {probability_sum:.1f}%")
    if abs(probability_sum - 100) > 0.01:
        st.warning(
            "Scenario probabilities do not sum to 100%. The probability-weighted total "
            "should not be interpreted as a complete expected-value estimate until they do."
        )

    if revenue_cases:
        rdf = pd.DataFrame(revenue_cases)
        st.dataframe(rdf, use_container_width=True, hide_index=True)
        weighted_total = sum(
            x["Probability-weighted value per share USD"] for x in revenue_cases
        )
        if abs(probability_sum - 100) <= 0.01:
            st.metric("Combined probability-weighted scenario value/share", f"${weighted_total:.4f}")
            if default_price > 0:
                st.metric("Combined scenario value / current price", f"{weighted_total/default_price:.2f}x")
        st.download_button(
            "⬇️ Download revenue scenarios",
            rdf.to_csv(index=False).encode("utf-8"),
            "biotech_v10_revenue_scenarios.csv",
            "text/csv",
        )

    st.markdown("#### E. Mandatory valuation warnings")
    warnings = []
    if valuation_share_source in {
        "Yahoo Finance only — unverified",
        "Manual estimate — unverified",
    }:
        warnings.append("Basic share count is not verified against a primary filing.")
    if cap_table_review != "Reconciled to primary filings":
        warnings.append("Fully diluted cap table is not reconciled.")
    if market_cap_input <= 0:
        warnings.append("Current equity market capitalization is missing.")
    if default_price <= 0:
        warnings.append("Current market price is missing.")
    if not warnings:
        st.success("Input-control checks passed. This does not validate the assumptions themselves.")
    else:
        for warning in warnings:
            st.error(warning)

    st.subheader("7. Diligence checklist")
    checklist = [
        "Reconcile basic shares to the latest 10-Q/10-K cover page and subsequent 8-Ks.",
        "List every warrant series: quantity, strike, expiry, cashless exercise, reset and blocker terms.",
        "Reconcile pre-funded warrants separately from ordinary warrants.",
        "Calculate option/RSU dilution and identify whether awards are already included in shares.",
        "Reconcile ATM authorization, shares sold, gross proceeds, fees and remaining capacity.",
        "Separate resale registrations from primary issuance; registered resale shares are not automatically newly issued.",
        "Model convertible notes using conversion discounts, floors, caps, accrued interest and default terms.",
        "Reconcile cash, restricted cash, debt, leases, payables and subsequent financing.",
        "Read trial results: endpoint, effect size, confidence intervals, p-values, missing data and adverse events.",
        "Confirm the sponsor and product relationship for every clinical trial and FDA record.",
        "Verify FDA designations and approvals in official FDA/company primary documents.",
        "Check paid revenue, gross margin, reimbursement, repeat orders, hospital adoption and customer concentration.",
        "Build downside, base and upside cases using the same fully diluted share count methodology.",
        "Check liquidity, dollar volume, bid-ask spread, reverse-split and listing-compliance risks.",
    ]
    for item in checklist:
        st.markdown(f"- [ ] {item}")

else:
    st.info("Enter tickers and your SEC contact email, then press Run V10.")
    st.code("ICU, CRVO")
    st.markdown(
        "**Workflow:** scan evidence → verify clinical records → inspect SEC filings → "
        "reconcile the cap table → model valuation cases → verify commercial assumptions."
    )
