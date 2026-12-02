"""Biotech Daily Intelligence V23.

Conservative research triage, not investment advice. ClinicalTrials.gov results are
only linked to a company when the lead sponsor can be matched; registry completion
is not a guaranteed data-readout date. SEC filing keyword hits are risk leads, not a
complete warrant/fully-diluted-capitalization audit.
"""
from __future__ import annotations

import os, re, csv, io, html, smtplib, time, json
from datetime import datetime, date
from zoneinfo import ZoneInfo
from email.message import EmailMessage
from collections import defaultdict

import requests
import yfinance as yf

TZ = ZoneInfo("Europe/Copenhagen")
SEC_EMAIL = os.getenv("SEC_CONTACT_EMAIL", "")
UA = {"User-Agent": f"BiotechDailyScanner contact {SEC_EMAIL or 'contact@example.com'}"}
NASDAQ_HEADERS = {**UA, "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}
CTG_HEADERS = {"User-Agent": "BiotechDailyScanner/16.0"}
MAX_CANDIDATES = int(os.getenv("MAX_CANDIDATES", "250"))
REQUEST_TIMEOUT = 35

SEEDS = """AARD ABCL ACLX ADAG ADMA ADPT AGEN AGIO ALLO ALMS ALNY AMAM AMLX ANAB ANTX
APLS ARCT ARDX ARQT ASMB ATRA AUPH AVTX AXSM BCYC BCRX BDTX BEAM BMEA BMRN
BNTX BPMC CABA CGEM CGON CGTX CLDX CLLS CMPS CMPX CNTA CRBU CRDF CRNX CYTK DNLI
ELDN ELEV ENTA EVAX EYPT FATE FDMT FOLD GPCR IMCR IMNM IMTX INSM IOVA ITCI JANX
KALV KPTI KYMR LQDA MCRB MDGL MGNX MIRM MLTX MRNA NBIX NMRA NUVL NVAX OMER
OVID PGEN PTGX QURE RAPT RARE RCKT RLAY RNAC RVMD SMMT SNDX SNTI STOK SYRE
TGTX TNGX TNYA VKTX VRDN XENE XERS ZNTL ZYME""".split()
DISCOVERY_TERMS = [
    "clinical stage biotechnology", "small cap biotech", "biopharmaceutical clinical trial",
    "rare disease biotechnology", "oncology biotechnology", "cell therapy biotech",
    "gene therapy biotechnology", "emerging biopharma", "orphan drug developer",
    "RNA therapeutics", "European biotechnology company", "Canadian biotechnology company",
]

# SEC filing text triage terms. A hit is an investigation prompt, not proof of dilution.
DILUTION_TERMS = {
    "warrant": "Warrant language",
    "pre-funded warrant": "Pre-funded warrant language",
    "at-the-market": "ATM / at-the-market language",
    "equity line": "Equity-line financing language",
    "securities purchase agreement": "Securities purchase agreement language",
    "convertible note": "Convertible-note language",
    "convertible promissory": "Convertible debt language",
    "registered direct": "Registered-direct offering language",
    "resale registration": "Resale-registration language",
    "sales agreement": "Sales-agreement / possible ATM language",
    "common stock offering": "Common-stock offering language",
    "underwritten offering": "Underwritten offering language",
}
RELEVANT_FORMS = {"S-1", "S-3", "S-1/A", "S-3/A", "424B1", "424B3", "424B5", "8-K", "10-Q", "10-K", "6-K", "F-1", "F-3"}

SESSION = requests.Session()
SESSION.headers.update(UA)


def get_json(url, params=None, headers=None):
    response = SESSION.get(url, params=params, headers=headers or UA, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response.json()


def get_text(url, headers=None):
    response = SESSION.get(url, headers=headers or UA, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response.text


def discover_candidates():
    found, warnings = {}, []
    for exchange in ("nasdaq", "nyse", "amex"):
        try:
            data = get_json(
                "https://api.nasdaq.com/api/screener/stocks",
                {"tableonly": "true", "limit": "5000", "offset": "0", "download": "true", "exchange": exchange},
                NASDAQ_HEADERS,
            )
            for item in data.get("data", {}).get("rows", []) or []:
                symbol = str(item.get("symbol") or "").strip().upper()
                desc = " ".join(str(item.get(k) or "") for k in ("name", "industry", "sector")).lower()
                if symbol and not any(c in symbol for c in ".^/ ") and any(
                    term in desc for term in ("biotech", "biopharma", "biopharmaceutical", "pharmaceutical", "therapeutics", "gene therapy", "cell therapy")
                ):
                    found.setdefault(symbol, str(item.get("name") or symbol))
        except Exception as exc:
            warnings.append(f"{exchange} screener: {exc}")
    for term in DISCOVERY_TERMS:
        try:
            data = get_json("https://query1.finance.yahoo.com/v1/finance/search", {"q": term, "quotesCount": 35, "newsCount": 0})
            for quote in data.get("quotes", []):
                symbol = str(quote.get("symbol") or "").upper()
                if quote.get("quoteType") == "EQUITY" and symbol and not any(c in symbol for c in "^/"):
                    found.setdefault(symbol, quote.get("shortname") or quote.get("longname") or symbol)
        except Exception as exc:
            warnings.append(f"Yahoo discovery '{term}': {exc}")
        time.sleep(0.12)
    for symbol in SEEDS:
        found.setdefault(symbol, symbol)
    # Always retain the separate portfolio watchlist, regardless of discovery.
    found.setdefault("ICU", "SeaStar Medical Holding Corporation")
    found.setdefault("CRVO", "CervoMed Inc.")
    return found, warnings


def _date(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def _age_days(s, today=None):
    d = _date(s)
    return (today or datetime.now(TZ).date()) .__sub__(d).days if d else None


def _sec_units_rows(facts, tag_names, instant=False):
    rows = []
    for taxonomy in facts.get("facts", {}).values():
        for tag in tag_names:
            for unit, values in taxonomy.get(tag, {}).get("units", {}).items():
                if unit != "USD":
                    continue
                for item in values:
                    if not item.get("end") or item.get("val") is None:
                        continue
                    if instant and item.get("start"):
                        continue
                    if not instant and not item.get("start"):
                        continue
                    rows.append(dict(item, _tag=tag))
    return rows


def latest_cash_fact(facts):
    """Unrestricted cash and cash equivalents; deliberately excludes restricted cash."""
    rows = _sec_units_rows(facts, ["CashAndCashEquivalentsAtCarryingValue"], instant=True)
    if not rows:
        return None
    rows.sort(key=lambda x: (x.get("end", ""), x.get("filed", "")))
    return rows[-1]


def latest_liquid_resources(facts):
    """Cash plus one non-duplicated current marketable/short-term investment fact.

    Restricted cash is excluded. We require matching balance-sheet dates so that
    stale investment balances are never added to a newer cash balance.
    """
    cash = latest_cash_fact(facts)
    investment_tags = [
        "ShortTermInvestments", "MarketableSecuritiesCurrent", "MarketableSecurities",
        "AvailableForSaleSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    ]
    investment_rows = _sec_units_rows(facts, investment_tags, instant=True)
    investments = None
    if cash:
        same_date = [r for r in investment_rows if r.get("end") == cash.get("end")]
        if same_date:
            # Select one aggregate concept only; never sum overlapping XBRL tags.
            priority = {tag: i for i, tag in enumerate(investment_tags)}
            same_date.sort(key=lambda r: (priority.get(r.get("_tag"), 999), r.get("filed", "")))
            investments = same_date[0]
    cash_value = float(cash["val"]) if cash else None
    investment_value = float(investments["val"]) if investments else 0.0
    total = (cash_value or 0.0) + investment_value if cash_value is not None else None
    return {
        "cash_fact": cash,
        "investment_fact": investments,
        "cash_value": cash_value,
        "investment_value": investment_value,
        "liquid_total": total,
        "liquid_date": cash.get("end") if cash else None,
        "liquid_composition": (
            f"cash {cash_value:,.0f} USD + marketable/short-term investments {investment_value:,.0f} USD"
            if cash_value is not None else "not reported"
        ),
    }


def derive_quarterly_cashflows(facts):
    """Return discrete quarterly CFO values, deriving quarters from YTD facts when needed."""
    rows = _sec_units_rows(
        facts,
        ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
        instant=False,
    )
    # Deduplicate the same tag/period by latest filing; then prefer primary tag for same period.
    dedup = {}
    for r in rows:
        start, end = r.get("start"), r.get("end")
        if not start or not end:
            continue
        try:
            days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
        except Exception:
            continue
        if not 65 <= days <= 380:
            continue
        key = (r.get("_tag"), start, end)
        if key not in dedup or r.get("filed", "") > dedup[key].get("filed", ""):
            r["_days"] = days
            dedup[key] = r
    rows = list(dedup.values())
    # Build best cumulative values per fiscal-year start/end and direct quarterly values.
    direct_by_end = {}
    ytd_by_start_end = defaultdict(dict)
    for r in rows:
        start, end, days = r["start"], r["end"], r["_days"]
        item = {"start": start, "end": end, "val": float(r["val"]), "filed": r.get("filed", ""), "tag": r.get("_tag"), "days": days}
        if 70 <= days <= 110:
            old = direct_by_end.get(end)
            if old is None or (item["tag"] == "NetCashProvidedByUsedInOperatingActivities" and old["tag"] != item["tag"]) or item["filed"] > old["filed"]:
                direct_by_end[end] = item
        elif 140 <= days <= 205 or 220 <= days <= 315 or 320 <= days <= 380:
            key = (start, end)
            old = ytd_by_start_end[key]
            if not old or (item["tag"] == "NetCashProvidedByUsedInOperatingActivities" and old["tag"] != item["tag"]) or item["filed"] > old["filed"]:
                ytd_by_start_end[key] = item
    # Direct quarterly observations take priority.
    quarters = dict(direct_by_end)
    # Derive a discrete quarter from cumulative year-to-date observations.
    by_start = defaultdict(list)
    for item in ytd_by_start_end.values():
        by_start[item["start"]].append(item)
    for start, group in by_start.items():
        group.sort(key=lambda x: x["end"])
        # If a direct Q1 cash-flow fact exists, use it as the cumulative baseline
        # before deriving Q2 from the six-month YTD amount.
        previous = None
        earlier_direct = [q for q in direct_by_end.values() if q.get("start") == start and q.get("end", "") < group[0]["end"]]
        if earlier_direct:
            previous = sorted(earlier_direct, key=lambda x: x["end"])[-1]
        for item in group:
            # Q1 cumulative can be used as Q1; later cumulative values need subtraction.
            qvalue = item["val"] if previous is None else item["val"] - previous["val"]
            end = item["end"]
            if end not in quarters:
                quarters[end] = {"start": start, "end": end, "val": qvalue, "filed": item["filed"], "tag": "YTD-derived", "days": item["days"]}
            previous = item
    result = sorted(quarters.values(), key=lambda x: x["end"])
    # Remove duplicate end dates caused by comparative taxonomies; latest filing wins.
    final = {}
    for q in result:
        old = final.get(q["end"])
        if old is None or (q["tag"] != "YTD-derived" and old["tag"] == "YTD-derived") or q["filed"] > old["filed"]:
            final[q["end"]] = q
    return sorted(final.values(), key=lambda x: x["end"])[-8:]


def financials_from_facts(facts):
    liquid = latest_liquid_resources(facts)
    cash = liquid["cash_fact"]
    quarters = derive_quarterly_cashflows(facts)
    latest4 = quarters[-4:]
    flows = [q["val"] for q in latest4]
    avg_flow = sum(flows) / len(flows) if flows else None
    burn_quarter = max(0.0, -avg_flow) if avg_flow is not None else None
    cash_value = liquid["cash_value"]
    liquid_value = liquid["liquid_total"]
    cash_date = liquid["liquid_date"]
    cash_filed = cash.get("filed") if cash else None
    cash_age = _age_days(cash_date)
    burn_date = max((q["end"] for q in latest4), default=None)
    burn_age = _age_days(burn_date)
    cash_fresh = cash_age is not None and 0 <= cash_age <= 180
    burn_fresh = burn_age is not None and 0 <= burn_age <= 180
    # Positive average CFO is not a cash-burn runway; report it as cash-generative.
    cash_generating = avg_flow is not None and avg_flow >= 0
    positive_quarters = sum(1 for q in latest4 if q["val"] >= 0)
    variable_cfo = len(latest4) >= 3 and positive_quarters >= 2 and avg_flow is not None and avg_flow < 0
    runway = (liquid_value / burn_quarter * 3.0) if liquid_value and liquid_value > 0 and burn_quarter and burn_quarter > 0 and cash_fresh and burn_fresh and not variable_cfo else None
    if cash_generating:
        freshness = "FRESH_CASH_GENERATING"
    elif variable_cfo:
        freshness = "VARIABLE_CFO_RUNWAY_NOT_RELIABLE"
    else:
        freshness = "FRESH_ENOUGH_FOR_SCREEN" if cash_fresh and burn_fresh else "STALE_OR_INCOMPLETE"
    return {
        "SEC cash USD": cash_value,
        "SEC short-term investments USD": liquid["investment_value"],
        "SEC liquid resources USD": liquid_value,
        "Cash composition": liquid["liquid_composition"],
        "Cash date": cash_date, "Cash filed date": cash_filed,
        "Cash age days": cash_age, "Latest burn quarter end": burn_date,
        "Burn data age days": burn_age, "Quarterly CFO average USD": avg_flow,
        "Quarters used for burn": len(flows), "Runway months": runway,
        "Cash freshness": freshness,
        "Operating cash-flow status": ("POSITIVE AVERAGE CFO — runway not applicable" if cash_generating else "VARIABLE CFO — simple runway suppressed" if variable_cfo else "NEGATIVE AVERAGE CFO — runway is an estimate"),
        "Quarterly CFO history": " | ".join(f"{q['end']}:{q['val']:.0f}" for q in latest4),
    }


def _instrument_extract(text, filing_date, form):
    """Extract structured filing leads. Values remain unverified until reconciled across filings."""
    out = []
    low = text.lower()
    patterns = [
        ("WARRANT", r"(?:up to\s+)?([\d,]{3,})\s+(?:shares of )?(?:common stock )?issuable upon (?:the )?exercise of (?:the )?(?:pre-funded )?warrants|([\d,]{3,})\s+(?:pre-funded )?warrants"),
        ("PRE_FUNDED_WARRANT", r"([\d,]{3,})\s+pre-funded warrants"),
        ("ATM_CAPACITY", r"(?:at-the-market|at the market|sales agreement).{0,180}?(?:up to|aggregate amount of|maximum aggregate offering price of)\s*\$?([\d,]+(?:\.\d+)?)\s*(million|billion)?"),
        ("CONVERTIBLE_PRINCIPAL", r"(?:aggregate principal amount|principal amount)\s+of\s+\$?([\d,]+(?:\.\d+)?)\s*(million|billion)?"),
        ("OFFERING_SHARES", r"([\d,]{3,})\s+(?:shares of )?common stock(?:, par value)?"),
    ]
    for kind, pattern in patterns:
        for m in list(re.finditer(pattern, low, flags=re.I))[:8]:
            raw = next((g for g in m.groups() if g and re.search(r'\d', g)), None)
            if not raw:
                continue
            excerpt = text[max(0, m.start()-180):min(len(text), m.end()+260)]
            amount = None
            try:
                amount = float(raw.replace(',', ''))
                unit = (m.group(m.lastindex) or '').lower() if m.lastindex else ''
                if unit == 'million': amount *= 1_000_000
                elif unit == 'billion': amount *= 1_000_000_000
            except Exception:
                pass
            out.append({"type": kind, "raw_value": raw, "numeric_value": amount,
                        "filing_date": filing_date, "form": form,
                        "excerpt": excerpt[:440]})
    return out


def _audit_instrument_evidence(row):
    """Create conservative instrument audit; never claim full dilution reconciliation."""
    details = str(row.get("Instrument Evidence Detail", ""))
    flags = str(row.get("Dilution evidence flags", ""))
    structured = row.get("Structured Instrument Leads", [])
    by_type = {}
    for item in structured:
        by_type.setdefault(item.get("type"), []).append(item)
    row["Warrant Lead Count"] = len(by_type.get("WARRANT", [])) + len(by_type.get("PRE_FUNDED_WARRANT", []))
    row["Pre-funded Warrant Lead Count"] = len(by_type.get("PRE_FUNDED_WARRANT", []))
    row["ATM Capacity Leads"] = "; ".join(f"${x['numeric_value']:,.0f} ({x['filing_date']} {x['form']})" for x in by_type.get("ATM_CAPACITY", []) if x.get("numeric_value") is not None) or "No numeric ATM capacity parsed — NOT proof of no ATM"
    row["Convertible Principal Leads"] = "; ".join(f"${x['numeric_value']:,.0f} ({x['filing_date']} {x['form']})" for x in by_type.get("CONVERTIBLE_PRINCIPAL", []) if x.get("numeric_value") is not None) or "No numeric convertible principal parsed — NOT proof of no converts"
    row["Offering Share Leads"] = "; ".join(f"{x['numeric_value']:,.0f} shares ({x['filing_date']} {x['form']})" for x in by_type.get("OFFERING_SHARES", []) if x.get("numeric_value") is not None) or "No numeric offering share count parsed"
    row["Instrument Lead Types"] = ", ".join(sorted(by_type)) or "No structured instrument lead parsed"
    row["Instrument Reconciliation Status"] = "NOT RECONCILED — filing snippets are leads; latest cap table and all outstanding instruments must be reconciled"
    row["Fully Diluted Shares Status"] = "NOT VERIFIED — no complete reconciliation of basic shares, warrants, pre-funded warrants, converts, options/RSUs and ATM shares"
    row["Dilution Audit Status"] = "PARTIAL EXTRACTION ONLY" if structured or (flags and "No keyword hits" not in flags) else "NO INSTRUMENT LEADS FOUND — NOT PROOF OF ZERO DILUTION"
    row["Dilution Audit Detail"] = details[:5000]


def sec_company_filing_data(cik, max_filings=10):
    result = {"Recent SEC filings": "", "Dilution evidence flags": "", "SEC filing scan status": "NOT SCANNED", "SEC filing excerpts": "", "Instrument Evidence Count": 0, "Instrument Evidence Detail": "NOT VERIFIED — no instrument-level extraction", "ATM Evidence": "NOT VERIFIED", "Warrant Evidence": "NOT VERIFIED", "Convertible Evidence": "NOT VERIFIED", "Share Offering Evidence": "NOT VERIFIED", "Structured Instrument Leads": []}
    submissions = get_json(f"https://data.sec.gov/submissions/CIK{cik}.json")
    recent = submissions.get("filings", {}).get("recent", {})
    forms, dates, accessions, docs = (recent.get(k, []) for k in ("form", "filingDate", "accessionNumber", "primaryDocument"))
    chosen = []
    for i, form in enumerate(forms):
        if form not in RELEVANT_FORMS:
            continue
        filing_date = dates[i] if i < len(dates) else ""
        age = _age_days(filing_date)
        if age is not None and age <= 450:
            chosen.append((filing_date, form, accessions[i], docs[i] if i < len(docs) else ""))
        if len(chosen) >= max_filings:
            break
    result["Recent SEC filings"] = "; ".join(f"{d} {f}" for d, f, _, _ in chosen)
    if not chosen:
        result["SEC filing scan status"] = "NO_RECENT_RELEVANT_FILINGS_FOUND"
        return result
    hits, excerpts = set(), []
    instrument_details = []
    scanned = 0
    for filing_date, form, accession, primary_doc in chosen:
        if not primary_doc:
            continue
        accession_nodash = accession.replace("-", "")
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession_nodash}/{primary_doc}"
        try:
            raw = get_text(url)
            text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
            text = re.sub(r"\s+", " ", text)
            lower = text.lower()
            result["Structured Instrument Leads"].extend(_instrument_extract(text, filing_date, form))
            scanned += 1
            for term, label in DILUTION_TERMS.items():
                for match in list(re.finditer(re.escape(term), lower))[:3]:
                    hits.add(label)
                    pos = match.start()
                    excerpt = text[max(0, pos - 220):min(len(text), pos + 480)]
                    excerpts.append(f"{filing_date} {form}: …{excerpt}…")
                    # Extract nearby numeric/contract terms as leads only; do not infer a verified balance.
                    if term in {"warrant", "pre-funded warrant", "convertible note", "convertible promissory", "at-the-market", "equity line", "sales agreement"}:
                        nums = re.findall(r"(?:\$\s?[\d,]+(?:\.\d+)?(?:\s?(?:million|billion))?|\b\d[\d,]*(?:\.\d+)?\s?(?:shares|warrants|per share|months|years)\b)", excerpt, flags=re.I)
                        instrument_details.append(f"{filing_date} {form} [{label}] nearby terms: {', '.join(nums[:8]) or 'no reliably parsed amount'}; excerpt: {excerpt[:420]}")
            time.sleep(0.12)
        except Exception:
            continue
    result["SEC filing scan status"] = f"SCANNED {scanned}/{len(chosen)} RECENT FILINGS" if scanned else "FILING_TEXT_UNAVAILABLE"
    result["Dilution evidence flags"] = "; ".join(sorted(hits)) if hits else "No keyword hits in sampled filings — NOT proof of no dilution"
    result["SEC filing excerpts"] = " || ".join(excerpts[:12])
    result["Instrument Evidence Count"] = len(instrument_details)
    result["Instrument Evidence Detail"] = " || ".join(instrument_details[:12]) if instrument_details else "No instrument detail extracted — NOT proof of zero dilution"
    result["ATM Evidence"] = "POTENTIAL ATM / sales agreement language found — reconcile remaining capacity and actual sales in latest filings" if any(x in hits for x in ("ATM / at-the-market language", "Sales-agreement / possible ATM language")) else "NOT VERIFIED — absence of keyword hit is not proof of no ATM"
    result["Warrant Evidence"] = "WARRANT language found — count, strike, expiry and cashless terms require reconciliation" if any("Warrant" in x for x in hits) else "NOT VERIFIED — absence of keyword hit is not proof of no warrants"
    result["Convertible Evidence"] = "CONVERTIBLE language found — principal, conversion price, caps and reset terms require reconciliation" if any("Convertible" in x for x in hits) else "NOT VERIFIED — absence of keyword hit is not proof of no converts"
    result["Share Offering Evidence"] = "Offering/resale language found — reconcile registered, issued and remaining shares" if any(x in hits for x in ("Registered-direct offering language", "Resale-registration language", "Common-stock offering language", "Underwritten offering language", "Securities purchase agreement language")) else "NOT VERIFIED — no offering keyword hit"
    return result


def _norm_name(s):
    s = (s or "").lower()
    s = re.sub(r"\b(incorporated|inc|corporation|corp|limited|ltd|plc|company|co|therapeutics|biotherapeutics)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def _trial_records(payload):
    records = []
    for study in payload.get("studies", []) or []:
        p = study.get("protocolSection", {})
        ident = p.get("identificationModule", {})
        status = p.get("statusModule", {})
        design = p.get("designModule", {})
        sponsor_mod = p.get("sponsorCollaboratorsModule", {})
        lead = sponsor_mod.get("leadSponsor", {}).get("name", "")
        collabs = [x.get("name", "") for x in sponsor_mod.get("collaborators", []) or []]
        phases = design.get("phases", []) or []
        interventions = p.get("armsInterventionsModule", {}).get("interventions", []) or []
        intervention_names = [x.get("name", "") for x in interventions if x.get("name")]
        primary = status.get("primaryCompletionDateStruct", {}) or {}
        records.append({
            "NCT ID": ident.get("nctId", ""), "Trial title": ident.get("briefTitle", ""),
            "Lead sponsor": lead, "Collaborators": "; ".join(collabs),
            "Trial phases": "; ".join(phases), "Trial status": status.get("overallStatus", ""),
            "Primary completion date": primary.get("date", ""),
            "Primary completion date type": primary.get("type", ""),
            "Interventions": "; ".join(intervention_names[:8]),
        })
    return records


def clinical_trials(company_name):
    out = {"Verified lead-sponsor trials": 0, "Active verified trials": 0,
           "Possible trial leads": 0, "Clinical phase evidence": "NOT VERIFIED",
           "Best verified phase": "", "Active best phase": "",
           "Next registry milestone": "", "Trial evidence": "", "CTG query status": "NOT QUERIED"}
    matches, query_errors = [], []
    for key in ("query.spons", "query.term"):
        try:
            payload = get_json("https://clinicaltrials.gov/api/v2/studies",
                {key: company_name, "pageSize": 100, "format": "json", "sort": "LastUpdatePostDate:desc"}, CTG_HEADERS)
            matches.extend(_trial_records(payload))
        except Exception as exc:
            query_errors.append(f"{key}: {exc}")
        time.sleep(0.1)
    unique = {x["NCT ID"]: x for x in matches if x.get("NCT ID")}
    matches = list(unique.values())
    company_norm = _norm_name(company_name)
    verified, possible = [], []
    for trial in matches:
        lead_norm = _norm_name(trial.get("Lead sponsor", ""))
        if company_norm and lead_norm and (company_norm in lead_norm or lead_norm in company_norm):
            verified.append(trial)
        else:
            possible.append(trial)
    phase_rank = {"PHASE3": 4, "PHASE2/PHASE3": 4, "PHASE2": 3, "PHASE1/PHASE2": 2, "PHASE1": 1}
    verified.sort(key=lambda t: max([phase_rank.get(p, 0) for p in t.get("Trial phases", "").split("; ")] or [0]), reverse=True)
    active_statuses = {"RECRUITING", "ACTIVE_NOT_RECRUITING", "NOT_YET_RECRUITING", "ENROLLING_BY_INVITATION"}
    active = [t for t in verified if t.get("Trial status") in active_statuses]
    def best_phase(items):
        phases = [p for t in items for p in t.get("Trial phases", "").split("; ") if p]
        return sorted(set(phases), key=lambda p: phase_rank.get(p, 0), reverse=True)[0] if phases else ""
    if verified:
        out["Verified lead-sponsor trials"] = len(verified)
        out["Clinical phase evidence"] = "LEAD-SPONSOR MATCH ONLY — product ownership/rights still require review"
        out["Best verified phase"] = best_phase(verified)
    if active:
        out["Active verified trials"] = len(active)
        out["Active best phase"] = best_phase(active)
        today = datetime.now(TZ).date()
        future = []
        for t in active:
            d = _date(t.get("Primary completion date"))
            if d and d >= today:
                future.append((d, t))
        if future:
            d, t = sorted(future, key=lambda x: x[0])[0]
            out["Next registry milestone"] = f"{d.isoformat()} ({t.get('Primary completion date type') or 'date type not stated'}; primary completion, NOT confirmed readout) — {t.get('NCT ID')}"
    evidence = active[:5] if active else verified[:5]
    if evidence:
        out["Trial evidence"] = " | ".join(
            f"{t.get('NCT ID')} {t.get('Trial phases') or 'phase not stated'} {t.get('Trial status')} lead sponsor={t.get('Lead sponsor')} intervention={t.get('Interventions') or 'not listed'}"
            for t in evidence)
        if not active:
            out["Trial evidence"] = "NO ACTIVE SPONSOR-MATCHED TRIALS FOUND; historical/closed records only: " + out["Trial evidence"]
    out["Possible trial leads"] = len(possible)
    if not verified and possible:
        out["Trial evidence"] = "Possible company-name search only; sponsor/product relation not verified: " + " | ".join(f"{t.get('NCT ID')} {t.get('Trial phases')} lead={t.get('Lead sponsor')}" for t in possible[:5])
    out["CTG query status"] = "; ".join(query_errors) if query_errors else f"OK — {len(matches)} unique records"
    out["Clinical Rights Audit"] = "REQUIRES PRIMARY-DOCUMENT REVIEW — confirm molecule, sponsor, ownership/licence, territory, economics and development responsibility in 10-K/10-Q/8-K and collaboration/licence agreements"
    out["Company Catalyst Audit"] = "REQUIRES COMPANY-ANNOUNCEMENT CONFIRMATION — registry completion dates are not readout dates; capture exact company IR release, announcement date, event and source URL"
    return out



def insider_form4_activity(cik, lookback_days=180, max_filings=20):
    """Screen recent Form 4 XML for open-market P-code purchases.

    This is a conservative signal screen, not a complete beneficial-ownership
    analysis. Derivative exercises, grants, gifts and tax withholding are not
    counted as open-market purchases.
    """
    out = {
        "Form 4 filings scanned": 0,
        "Insider open-market purchase count": 0,
        "Insider open-market purchase USD": 0.0,
        "Insider purchase evidence": "NOT VERIFIED",
        "Insider purchase status": "NOT SCANNED",
    }
    try:
        sub = get_json(f"https://data.sec.gov/submissions/CIK{cik}.json")
        recent = sub.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        dates = recent.get("filingDate", [])
        accessions = recent.get("accessionNumber", [])
        docs = recent.get("primaryDocument", [])
        selected = []
        for i, form in enumerate(forms):
            if form not in {"4", "4/A"}:
                continue
            filed = dates[i] if i < len(dates) else ""
            age = _age_days(filed)
            if age is not None and 0 <= age <= lookback_days:
                selected.append((filed, accessions[i], docs[i] if i < len(docs) else ""))
            if len(selected) >= max_filings:
                break
        purchases, total_usd, evidence = 0, 0.0, []
        import xml.etree.ElementTree as ET
        for filed, accession, doc in selected:
            if not doc:
                continue
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{doc}"
            try:
                root = ET.fromstring(get_text(url))
                for tx in root.findall('.//nonDerivativeTransaction'):
                    code = (tx.findtext('./transactionCoding/transactionCode') or '').strip().upper()
                    if code != 'P':
                        continue
                    shares = tx.findtext('./transactionAmounts/transactionShares/value')
                    price = tx.findtext('./transactionAmounts/transactionPricePerShare/value')
                    owner = root.findtext('.//reportingOwner/reportingOwnerId/rptOwnerName') or 'Reporting owner'
                    try:
                        value = float(shares or 0) * float(price or 0)
                    except (TypeError, ValueError):
                        value = 0.0
                    purchases += 1
                    total_usd += value
                    evidence.append(f"{filed}: {owner} open-market P purchase; approx. ${value:,.0f}")
                time.sleep(0.08)
            except Exception:
                continue
        out.update({
            "Form 4 filings scanned": len(selected),
            "Insider open-market purchase count": purchases,
            "Insider open-market purchase USD": round(total_usd, 2),
            "Insider purchase evidence": " | ".join(evidence[:8]) if evidence else "No P-code open-market purchases found in sampled Form 4s; not proof of no insider buying",
            "Insider purchase status": "SCANNED" if selected else "NO RECENT FORM 4 FILINGS",
        })
    except Exception as exc:
        out["Insider purchase status"] = f"ERROR: {str(exc)[:100]}"
        out["Insider purchase evidence"] = "NOT VERIFIED — Form 4 scan failed"
    return out

def analyze_company(symbol, discovered_name, cik_map):
    row = {"Ticker": symbol, "Company": discovered_name, "Price USD": None, "Market cap USD": None}
    risks, notes = [], []
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.get_info()
        row["Company"] = info.get("shortName") or info.get("longName") or discovered_name
        row["Market cap USD"] = info.get("marketCap")
        history = ticker.history(period="5d")
        if not history.empty:
            row["Price USD"] = float(history["Close"].dropna().iloc[-1])
    except Exception as exc:
        risks.append(f"Market data unavailable: {str(exc)[:120]}")
    cik = cik_map.get(symbol)
    if cik:
        try:
            facts = get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
            row.update(financials_from_facts(facts))
        except Exception as exc:
            risks.append(f"SEC companyfacts unavailable: {str(exc)[:120]}")
        try:
            row.update(sec_company_filing_data(cik))
        except Exception as exc:
            row["SEC filing scan status"] = f"ERROR: {str(exc)[:120]}"
            row["Dilution evidence flags"] = "NOT VERIFIED — SEC filing scan failed"
            risks.append("SEC filing text scan failed")
    else:
        row["SEC filing scan status"] = "NO SEC CIK MATCH"
        row["Dilution evidence flags"] = "NOT VERIFIED — no SEC CIK"
        risks.append("No SEC CIK match")
    if cik:
        row.update(insider_form4_activity(cik))
    else:
        row.update({"Form 4 filings scanned": 0, "Insider open-market purchase count": 0, "Insider open-market purchase USD": 0.0, "Insider purchase evidence": "NOT VERIFIED — no SEC CIK", "Insider purchase status": "NO SEC CIK MATCH"})
    try:
        row.update(clinical_trials(row["Company"]))
    except Exception as exc:
        row["CTG query status"] = f"ERROR: {str(exc)[:120]}"
        row["Clinical phase evidence"] = "NOT VERIFIED — query failed"
        risks.append("ClinicalTrials.gov query failed")
    if row.get("Runway months") is None:
        risks.append("Runway unavailable — inspect latest quarterly filing and cash restrictions")
    elif row["Runway months"] < 6:
        risks.append(f"Short estimated runway: {row['Runway months']:.1f} months")
    elif row["Runway months"] < 12:
        risks.append(f"Runway below 12 months: {row['Runway months']:.1f} months")
    if row.get("SEC filing scan status", "").startswith("SCANNED") and "No keyword hits" in row.get("Dilution evidence flags", ""):
        notes.append("No dilution keyword hits in sampled filings; this is not proof of no warrants/ATM/converts")
    elif row.get("Dilution evidence flags") and "NOT VERIFIED" not in row.get("Dilution evidence flags", ""):
        risks.append(row["Dilution evidence flags"])
    row["Risk flags"] = "; ".join(dict.fromkeys(risks)) or "No automatic red flags in scanned sources — manual diligence required"
    row["Evidence notes"] = "; ".join(notes) or "See clinical trial and SEC filing evidence fields"
    return row


def score_company(row):
    """V23: separate opportunity score, evidence confidence and traffic-light status."""
    score, reasons = 40, []
    def num(v):
        try:
            return float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None
    mc = num(row.get("Market cap USD"))
    runway = num(row.get("Runway months"))
    if mc is None:
        score -= 10; reasons.append("market cap missing -10")
    elif mc <= 500_000_000:
        score += 15; reasons.append("core small-cap <=$500m +15")
    elif mc <= 1_000_000_000:
        score += 4; reasons.append("near-miss $500m-$1bn +4")
    elif mc <= 2_000_000_000:
        score -= 12; reasons.append("above target $1bn-$2bn -12")
    else:
        score -= 30; reasons.append("outside target >$2bn -30")

    cfo = str(row.get("Operating cash-flow status", ""))
    if cfo.startswith("POSITIVE"):
        score += 8; reasons.append("positive operating cash flow +8")
    elif cfo.startswith("VARIABLE"):
        reasons.append("variable cash flow; runway not relied upon")
    elif runway is None:
        score -= 10; reasons.append("runway unknown -10")
    elif runway >= 24:
        score += 18; reasons.append("runway >=24m +18")
    elif runway >= 18:
        score += 12; reasons.append("runway >=18m +12")
    elif runway >= 12:
        score += 5; reasons.append("runway >=12m +5")
    elif runway < 6:
        score -= 22; reasons.append("runway <6m -22")
    else:
        score -= 14; reasons.append("runway 6-11m -14")

    phase = str(row.get("Active best phase", "")).upper().replace(" ", "")
    active = num(row.get("Active verified trials")) or 0
    if active > 0 and "PHASE3" in phase:
        score += 20; reasons.append("active Phase 3 sponsor-match +20; rights not proven")
    elif active > 0 and "PHASE2" in phase:
        score += 16; reasons.append("active Phase 2 sponsor-match +16; rights not proven")
    elif active > 0 and "PHASE1" in phase:
        score += 6; reasons.append("active Phase 1 sponsor-match +6; rights not proven")
    else:
        reasons.append("no active matched clinical phase; no clinical bonus")
    if row.get("Next registry milestone"):
        score += 2; reasons.append("registry milestone exists +2; not confirmed readout")
    insider_count = num(row.get("Insider open-market purchase count")) or 0
    insider_usd = num(row.get("Insider open-market purchase USD")) or 0
    if insider_count > 0 and insider_usd >= 50000:
        score += 5; reasons.append("Form 4 open-market insider purchases >=$50k +5")
    elif insider_count > 0 and insider_usd > 0:
        score += 2; reasons.append("Form 4 open-market insider purchase detected +2")

    dilution = str(row.get("Dilution evidence flags", ""))
    if dilution and "No keyword hits" not in dilution and "NOT VERIFIED" not in dilution:
        n = min(5, max(1, len([x for x in dilution.split(";") if x.strip()])))
        score -= 5*n; reasons.append(f"SEC financing flags -{5*n}; manual review required")
    else:
        score -= 7; reasons.append("dilution instruments not fully reconciled -7")

    sec_ok = str(row.get("SEC filing scan status", "")).startswith("SCANNED")
    cash_ok = row.get("Cash freshness") in ("FRESH_ENOUGH_FOR_SCREEN", "FRESH_CASH_GENERATING", "VARIABLE_CFO_RUNWAY_NOT_RELIABLE")
    has_cash_date = bool(row.get("Cash date"))
    has_trials = active > 0
    form4_ok = str(row.get("Insider purchase status", "")).startswith(("SCANNED", "NO RECENT"))
    # V23 reports independent evidence dimensions. Sponsor match and keyword scans
    # are not upgraded into legal rights or complete capitalization verification.
    clinical_conf = 20 if has_trials else 0
    if has_trials and str(row.get("Clinical Rights Status", "")).startswith("VERIFIED"):
        clinical_conf = 100
    finance_conf = 0
    finance_conf += 25 if cash_ok else 0
    finance_conf += 15 if has_cash_date else 0
    finance_conf += 20 if sec_ok else 0
    finance_conf += 10 if str(row.get("Dilution evidence flags", "")) else 0
    dilution_conf = 0
    dilution_conf += 20 if sec_ok else 0
    dilution_conf += 10 if str(row.get("Dilution evidence flags", "")) else 0
    if str(row.get("Fully Diluted Shares Status", "")).startswith("VERIFIED"):
        dilution_conf = 100
    insider_conf = 100 if form4_ok else 0
    insider_conf = min(100, insider_conf)
    catalyst_conf = 20 if row.get("Next registry milestone") else 0
    if str(row.get("Catalyst Quality", "")).startswith("VERIFIED COMPANY ANNOUNCEMENT"):
        catalyst_conf = 100
    confidence = round((clinical_conf + finance_conf + dilution_conf + insider_conf + catalyst_conf) / 5)
    rights_verified = str(row.get("Clinical Rights Status", "")).startswith("VERIFIED")
    fd_verified = str(row.get("Fully Diluted Shares Status", "")).startswith("VERIFIED")
    row["V23 Clinical Evidence Confidence %"] = clinical_conf
    row["V23 Financing Evidence Confidence %"] = finance_conf
    row["V23 Dilution Evidence Confidence %"] = dilution_conf
    row["V23 Insider Evidence Confidence %"] = insider_conf
    row["V23 Catalyst Evidence Confidence %"] = catalyst_conf
    if not has_trials: score = min(score, 54)
    if not sec_ok: score = min(score, 59)
    score = max(0, min(100, int(round(score))))

    # Green requires independently verified clinical rights and fully diluted shares.
    if score >= 75 and confidence >= 85 and mc is not None and mc <= 500_000_000 and active > 0 and rights_verified and fd_verified:
        light, label = "GREEN", "GREEN — documented research candidate"
    elif score >= 55 and mc is not None and mc <= 1_000_000_000:
        light, label = "YELLOW", "YELLOW — investigate; evidence or risk checks incomplete"
    else:
        light, label = "RED", "RED — low priority / outside target / major evidence gaps"

    row["V23 Opportunity Score"] = score
    row["V23 Evidence Confidence %"] = confidence
    row["V23 Evidence Confidence"] = "HIGH" if confidence >= 85 else "MEDIUM" if confidence >= 60 else "LOW"
    row["V23 Evidence Breakdown"] = f"Clinical {clinical_conf}% | Financing {finance_conf}% | Dilution {dilution_conf}% | Insider {insider_conf}% | Catalyst {catalyst_conf}%"
    row["V23 Traffic Light"] = light
    row["V23 Traffic Light Label"] = label
    row["V23 Score Explanation"] = "; ".join(reasons)
    row["V23 Fully Diluted Shares Status"] = "NOT VERIFIED — SEC keyword/excerpt extraction is a lead only; reconcile every warrant/pre-funded warrant, convert, option/RSU, ATM issuance and share count against latest 10-Q/10-K/prospectus"
    row["V23 Clinical Rights Status"] = "NOT VERIFIED — lead-sponsor match is not proof of product ownership/licence; verify molecule, rights, territory, economics and development obligations in primary agreements"
    row["V23 Catalyst Quality"] = "NOT VERIFIED — registry completion date is not a readout; require a dated company IR/SEC announcement and source URL"
    row["V23 Dilution Audit Checklist"] = "Pending: warrants count/strike/expiry/cashless terms; pre-funded warrants; convertible principal/conversion/reset/cap; ATM capacity and actual shares sold; equity awards; basic shares; treasury-stock/if-converted fully diluted shares"
    row["V23 Rights Audit Checklist"] = "Pending: exact intervention/molecule; company ownership or licence; territory; royalties/milestones; partner responsibilities; current programme status"
    row["V23 Catalyst Audit Checklist"] = "Pending: company announcement URL; announcement date; event/readout; expected window; registry NCT and completion date cross-check"
    row["V23 Universe Fit"] = "CORE TARGET <=$500M" if mc is not None and mc <= 500_000_000 else "NEAR-MISS $500M-$1B" if mc is not None and mc <= 1_000_000_000 else "OUTSIDE TARGET SIZE" if mc is not None else "MARKET CAP UNKNOWN"
    row["V23 Label"] = label
    # Recalculate a transparent, differentiated confidence from independently observed evidence.
    # Sponsor-match, filing keyword hits and registry dates remain partial evidence only.
    clinical_conf = 20 if has_trials else 0
    finance_conf = (25 if cash_ok else 0) + (15 if has_cash_date else 0) + (20 if sec_ok else 0)
    dilution_conf = 15 if row.get("Instrument Evidence Count", 0) else (5 if sec_ok else 0)
    insider_conf = 60 if form4_ok else 0  # confirms scan coverage, not complete insider ownership
    catalyst_conf = 20 if row.get("Next registry milestone") else 0
    # Rights and fully-diluted capitalization remain 0 until actual primary-document reconciliation.
    row["V23 Clinical Evidence Confidence %"] = clinical_conf
    row["V23 Financing Evidence Confidence %"] = min(60, finance_conf)
    row["V23 Dilution Evidence Confidence %"] = dilution_conf
    row["V23 Insider Evidence Confidence %"] = insider_conf
    row["V23 Catalyst Evidence Confidence %"] = catalyst_conf
    row["V23 Rights Evidence Confidence %"] = 0
    row["V23 Fully Diluted Cap Table Confidence %"] = 0
    row["V23 Evidence Confidence %"] = round((clinical_conf + min(60, finance_conf) + dilution_conf + insider_conf + catalyst_conf + 0 + 0) / 7)
    row["V23 Evidence Confidence"] = "HIGH" if row["V23 Evidence Confidence %"] >= 80 else "MEDIUM" if row["V23 Evidence Confidence %"] >= 55 else "LOW"
    _audit_instrument_evidence(row)
    return score


def send_report(rows, warnings, timestamp):
    sender = os.environ["GMAIL_SENDER"]
    app_password = os.environ["GMAIL_APP_PASSWORD"]
    recipient = os.getenv("REPORT_TO", "superlauge99@gmail.com")
    for row in rows:
        score_company(row)
    rows.sort(key=lambda r: (-(r.get("V23 Opportunity Score") or 0), -(r.get("V23 Evidence Confidence %") or 0), r.get("Ticker", "")))
    watch = {r.get("Ticker"): r for r in rows if r.get("Ticker") in ("ICU", "CRVO")}
    candidates = [r for r in rows if r.get("Ticker") not in ("ICU", "CRVO")]
    core = [r for r in candidates if r.get("V23 Universe Fit") == "CORE TARGET <=$500M"]
    top = core[:5]
    near_miss = [r for r in candidates if r.get("V23 Universe Fit") == "NEAR-MISS $500M-$1B"][:5]
    fields = list(dict.fromkeys(k for row in rows for k in row.keys()))
    csv_buffer = io.StringIO()
    writer = csv.DictWriter(csv_buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader(); writer.writerows(rows)

    def esc(v): return html.escape(str(v if v not in (None, "") else "N/A"))
    def money(v):
        try:
            x = float(v)
            if x >= 1e9: return f"${x/1e9:.2f}B"
            if x >= 1e6: return f"${x/1e6:.1f}M"
            return f"${x:,.0f}"
        except (TypeError, ValueError): return "N/A"
    def phase_text(r):
        phase = r.get("Active best phase") or "Ikke verificeret"
        return f"{phase} — active sponsor-match; product rights need review" if r.get("Active verified trials") else "Ingen aktiv fase verificeret"
    def candidate_html(i, r):
        runway = r.get("Runway months")
        runway_txt = f"{float(runway):.1f} mdr. (estimat)" if runway is not None else "Ikke beregnet"
        return (
            f"<tr><td><b>#{i} {esc(r.get('Ticker'))} — {esc(r.get('Company'))}</b><br><span class='muted'>{esc(r.get('V23 Label'))}</span></td>"
            f"<td><b>{esc(r.get('V23 Opportunity Score'))}/100</b><br>{esc(r.get('V23 Evidence Confidence'))}<br>{esc(r.get('V23 Evidence Confidence %'))}% evidens</td>"
            f"<td>{esc(phase_text(r))}<br><span class='muted'>{esc(r.get('Active verified trials', 0))} lead-sponsor trial(s)</span></td>"
            f"<td>{money(r.get('Market cap USD'))}<br>Runway: {esc(runway_txt)}</td></tr>"
            f"<tr><td colspan='4' class='detail'><b>Registry:</b> {esc(r.get('Trial evidence'))}<br><b>Næste registrerede milepæl:</b> {esc(r.get('Next registry milestone'))}"
            f"<br><b>SEC-finansieringsflag:</b> {esc(r.get('Dilution evidence flags'))}<br><b>SEC filing scan:</b> {esc(r.get('SEC filing scan status'))}"
            f"<br><b>Likvide midler:</b> {money(r.get('SEC liquid resources USD'))}; {esc(r.get('Cash composition'))}; dato {esc(r.get('Cash date'))}; cash age {esc(r.get('Cash age days'))} dage; burn-data age {esc(r.get('Burn data age days'))} dage"
            f"<br><b>Cash-flow:</b> {esc(r.get('Operating cash-flow status'))}"
            f"<br><b>Insider Form 4:</b> {esc(r.get('Insider purchase status'))}; {esc(r.get('Insider open-market purchase count'))} open-market purchases; approx. {money(r.get('Insider open-market purchase USD'))}<br><b>Insider evidence:</b> {esc(r.get('Insider purchase evidence'))}"
            f"<br><b>Katalysatorforbehold:</b> {esc(r.get('V23 Catalyst Quality'))}<br><b>Rettigheder:</b> {esc(r.get('V23 Clinical Rights Status'))}<br><b>Udvanding:</b> {esc(r.get('V23 Fully Diluted Shares Status'))}<br><b>Warrant:</b> {esc(r.get('Warrant Evidence'))}<br><b>ATM:</b> {esc(r.get('ATM Evidence'))}<br><b>Konvertible:</b> {esc(r.get('Convertible Evidence'))}<br><b>Instrumentuddrag:</b> {esc(r.get('Instrument Evidence Detail'))}<br><b>Warrant leads:</b> {esc(r.get('Warrant Lead Count'))}; <b>ATM-capacity leads:</b> {esc(r.get('ATM Capacity Leads'))}; <b>Convertible leads:</b> {esc(r.get('Convertible Principal Leads'))}<br><b>Udvandingsaudit:</b> {esc(r.get('Dilution Audit Status'))}<br><b>Evidensfordeling:</b> {esc(r.get('V23 Evidence Breakdown'))}"
            f"<br><b>Risici:</b> {esc(r.get('Risk flags'))}<br><b>Score:</b> {esc(r.get('V23 Score Explanation'))}</td></tr>"
        )
    top_rows = "".join(candidate_html(i, r) for i, r in enumerate(top, 1))
    watch_rows = []
    for ticker in ("ICU", "CRVO"):
        r = watch.get(ticker)
        if r:
            watch_rows.append(f"<tr><td><b>{ticker} — {esc(r.get('Company'))}</b></td><td>{esc(r.get('V23 Opportunity Score'))}/100</td><td>{esc(r.get('V23 Evidence Confidence'))}</td><td>{esc(r.get('Risk flags'))}<br><b>Finansiering:</b> {esc(r.get('Dilution evidence flags'))}</td></tr>")
        else:
            watch_rows.append(f"<tr><td><b>{ticker}</b></td><td colspan='3'>Ikke returneret i denne scanning — kræver særskilt kontrol</td></tr>")
    fresh = sum(1 for r in rows if r.get("Cash freshness") in ("FRESH_ENOUGH_FOR_SCREEN", "FRESH_CASH_GENERATING", "VARIABLE_CFO_RUNWAY_NOT_RELIABLE"))
    runway_known = sum(1 for r in rows if r.get("Runway months") is not None)
    phase_verified = sum(1 for r in rows if int(r.get("Active verified trials", 0) or 0) > 0)
    filing_scanned = sum(1 for r in rows if str(r.get("SEC filing scan status", "")).startswith("SCANNED"))
    warning_html = "".join(f"<li>{esc(w)}</li>" for w in warnings[:15]) or "<li>Ingen discovery-advarsler rapporteret</li>"
    body = f"""<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'><style>
    body{{margin:0;background:#f1f5f9;font-family:Arial,sans-serif;color:#172033}}.wrap{{max-width:980px;margin:auto;padding:16px}}.hero{{background:#10243a;color:white;padding:24px;border-radius:12px 12px 0 0}}.panel{{background:white;padding:20px;border:1px solid #e2e8f0}}.muted{{color:#64748b;font-size:12px}}.stats{{display:flex;flex-wrap:wrap;gap:10px}}.stat{{background:#f8fafc;padding:12px;border-radius:8px;min-width:120px}}.warning{{background:#fffbeb;border-left:4px solid #d97706;padding:14px;margin:18px 0}}table{{width:100%;border-collapse:collapse;font-size:13px}}th{{background:#f1f5f9;text-align:left}}td,th{{padding:10px;border-bottom:1px solid #e2e8f0;vertical-align:top}}.detail{{background:#fafafa;color:#334155;padding:8px 12px 14px;line-height:1.55}}
    </style></head><body><div class='wrap'><div class='hero'><div style='letter-spacing:2px;color:#a8c7df;font-size:12px'>BIOTECH DAILY INTELLIGENCE</div><h1>V23 — Small-cap biotech intelligence</h1><div>{esc(timestamp)} · Europe/Copenhagen</div></div><div class='panel'>
    <div class='stats'><div class='stat'><b style='font-size:24px'>{len(rows)}</b><br>Analyserede selskaber</div><div class='stat'><b style='font-size:24px'>{len(top)}</b><br>Research-prioriteter</div><div class='stat'><b style='font-size:24px'>{phase_verified}</b><br>Lead-sponsor-match på trials</div><div class='stat'><b style='font-size:24px'>{fresh}</b><br>Friske cash/burn-data</div><div class='stat'><b style='font-size:24px'>{runway_known}</b><br>Runway-estimater</div><div class='stat'><b style='font-size:24px'>{filing_scanned}</b><br>SEC filing-tekster scannet</div></div>
    <div class='warning'><b>Sådan skal rapporten læses:</b> Opportunity Score er en research-prioritet — ikke sandsynlighed for klinisk succes eller kursstigning. Evidence Confidence er separat. Core-listen begrænses til markedsværdi <= $500M; selskaber udenfor vises separat. ClinicalTrials.gov lead-sponsor-match bekræfter ikke alene, at selskabet ejer/interesserer sig for interventionen. Primær completion date er en forsøgsregisterdato, ikke en garanteret readout. SEC-keyword-scan er en risikoscreening, ikke en fuld opgørelse af warrants, ATM, konvertible værdipapirer eller fuldt udvandet aktieantal. Form 4-screeningen tæller kun transaktionskode P i udvalgte filings; den er ikke komplet insider-ejerskabsanalyse. Ingen keyword hits betyder ikke, at udvanding ikke findes.</div>
    <p><b>Trafiklys:</b> 🟢 GREEN = høj prioritet (stadig research) · 🟡 YELLOW = undersøg nærmere · 🔴 RED = lav prioritet eller væsentlige datamangler.</p><h2>DAGENS BEDSTE MULIGHEDER — top 5 først; fuld core-liste i CSV (markedsværdi <= $500M)</h2><p class='muted'>Sorteret efter score og evidensdækning. Kandidater med utilstrækkelig dokumentation får scoreloft og lavere evidensstatus.</p><table><tr><th>Selskab</th><th>Score / evidens</th><th>Klinik</th><th>Størrelse / runway</th></tr>{top_rows}</table>
    <h2>Sekundær shortlist ($500M-$1B)</h2><p>{", ".join(esc(r.get("Ticker")) for r in near_miss) or "Ingen kvalificerede nærkandidater"}</p><h2>Særskilt watchlist — altid med</h2><table><tr><th>Ticker</th><th>Score</th><th>Evidens</th><th>Flag</th></tr>{''.join(watch_rows)}</table>
    <h2>Datadækning</h2><ul><li>Cash freshness: {fresh}/{len(rows)} selskaber med cash og burn-data inden for 180 dage.</li><li>Runway: {runway_known}/{len(rows)} selskaber med beregneligt estimat.</li><li>ClinicalTrials.gov lead-sponsor-match: {phase_verified}/{len(rows)} selskaber.</li><li>SEC filing-tekster scannet: {filing_scanned}/{len(rows)} selskaber. Kun udvalgte nyere relevante filings.</li><li>Form 4: open-market P-code transaktioner screenet særskilt; grants, optioner og øvrige ejerændringer er ikke insiderkøb.</li><li>V23 udtrækker strukturerede instrument-leads (warrantantal, ATM-beløb, konvertibel hovedstol og udbudte aktier) fra tekstuddrag. Det er fortsat ikke en fuld afstemning; beløb kan overlappe på tværs af filings.</li><li>Kliniske rettigheder og selskabsbekræftede katalysatorer forbliver markeret NOT VERIFIED, indtil primærdokument og officiel meddelelse er dokumenteret.</li></ul>
    <h2>Discovery-advarsler</h2><ul>{warning_html}</ul>
    <p class='muted' style='border-top:1px solid #e2e8f0;padding-top:14px'>Automatisk screening — ikke investeringsrådgivning. Runway er et estimat baseret på SEC XBRL cash og afledte kvartalsvise operating cash flows; det kan overse restricted cash, senere finansiering, milepælsbetalinger, ændringer i burn og regnskabsmæssige klassifikationer. Bekræft væsentlige oplysninger i selskabernes egne filings, forsøgsregistre og officielle meddelelser. Fuldt udvandet aktieantal er ikke verificeret. SEC-instrumentuddrag er kun leads. Kliniske rettigheder kræver aftalegennemgang; katalysatorer kræver selskabsmeddelelse. Fuld kandidatliste, rå evidens og SEC-uddrag er vedhæftet som CSV.</p>
    </div></div></body></html>"""
    msg = EmailMessage()
    msg["Subject"] = f"Biotech Daily Intelligence V23 — {timestamp[:10]} — {len(rows)} selskaber"
    msg["From"], msg["To"] = sender, recipient
    msg.set_content(f"V23 biotech-rapport: {len(rows)} selskaber analyseret; {len(top)} core small-cap kandidater. ICU og CRVO vises separat. Instrumentuddrag, kliniske rettighedschecklister og katalysator-checklister er med; de er ikke automatisk juridisk verificeret. Se HTML og CSV.")
    msg.add_alternative(body, subtype="html")
    msg.add_attachment(csv_buffer.getvalue().encode("utf-8-sig"), maintype="text", subtype="csv", filename="biotech_daily_scan_v23.csv")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=35) as smtp:
        smtp.login(sender, app_password)
        smtp.send_message(msg)


def main():
    now = datetime.now(TZ)
    if now.hour != 8 and os.getenv("FORCE_SCAN", "0") != "1":
        print(f"Skip: local time is {now:%H:%M}; intended send time is 08:00.")
        return
    candidates, warnings = discover_candidates()
    symbols = list(candidates.items())[:MAX_CANDIDATES]
    sec_data = get_json("https://www.sec.gov/files/company_tickers.json")
    cik_map = {str(v["ticker"]).upper(): str(v["cik_str"]).zfill(10) for v in sec_data.values() if v.get("ticker") and v.get("cik_str") is not None}
    results = []
    for index, (symbol, name) in enumerate(symbols, 1):
        try:
            results.append(analyze_company(symbol, name, cik_map))
        except Exception as exc:
            results.append({"Ticker": symbol, "Company": name, "Risk flags": f"Scan error: {str(exc)[:180]}", "Evidence notes": "No reliable analysis returned"})
        if index % 10 == 0:
            print(f"Analysed {index}/{len(symbols)}")
        time.sleep(0.15)
    existing = {r.get("Ticker") for r in results}
    for symbol, fallback in (("ICU", "SeaStar Medical Holding Corporation"), ("CRVO", "CervoMed Inc.")):
        if symbol not in existing:
            try:
                results.append(analyze_company(symbol, fallback, cik_map))
            except Exception as exc:
                results.append({"Ticker": symbol, "Company": fallback, "Risk flags": str(exc)[:180]})
    stamp = now.strftime("%Y-%m-%d %H:%M")
    send_report(results, warnings, stamp)
    print(f"V23 report sent to {os.getenv('REPORT_TO', 'superlauge99@gmail.com')}")


if __name__ == "__main__":
    main()
