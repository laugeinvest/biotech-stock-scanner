"""Biotech Daily Intelligence V33.1.

Conservative research triage, not investment advice. ClinicalTrials.gov results are
only linked to a company when the lead sponsor can be matched; registry completion
is not a guaranteed data-readout date. SEC filing keyword hits are risk leads, not a
complete warrant/fully-diluted-capitalization audit. V32 adds ASX local-announcement and quarterly-report enrichment for Australian candidates, while retaining a separately budgeted international candidate pool, market-aware inclusion
and explicit domestic/international reporting. It retains V30 exchange-targeted
international discovery queries, multi-market suffix diagnostics, robust ASX CSV parsing, and retains stricter share-count comparability, narrower instrument-text leads, and deduplicated
Form 4 P-code purchase evidence. Instrument mentions remain leads only: no inferred fully
diluted share count is produced without contract-level reconciliation.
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
# Separate domestic and international capacity so a large US universe cannot crowd
# foreign discoveries out of the analysis.
MAX_CANDIDATES = int(os.getenv("MAX_CANDIDATES", "300"))
INTERNATIONAL_MAX_CANDIDATES = int(os.getenv("INTERNATIONAL_MAX_CANDIDATES", "200"))
STATE_DIR = os.getenv("SCANNER_STATE_DIR", ".scanner_state")
STATE_FILE = os.path.join(STATE_DIR, "history.json")
DISCOVERY_META = {}
DISCOVERY_STATS = {"nasdaq_rows": 0, "nasdaq_matches": 0, "yahoo_queries_ok": 0, "yahoo_quotes": 0, "yahoo_matches": 0, "seed_count": 0, "international_suffix_matches": 0}
REQUEST_TIMEOUT = 35
SCANNER_VERSION = "V33.1"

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
    "Australian biotechnology company", "Swiss biotech clinical stage",
    "UK biotech clinical stage", "German biotechnology company",
    "French biotechnology company", "Japanese biotechnology company",
    "small cap pharmaceutical NASDAQ NYSE AMEX TSX", "clinical stage biotech ASX LSE TSX",
    "orphan drug biotech public company", "Phase 2 biotech company public",
    "public biotechnology companies Europe", "listed biotech companies Canada",
    "listed biotechnology companies Australia", "listed pharmaceutical companies UK",
    "biotechnology stocks Japan", "clinical biotechnology stocks Switzerland",
    "biotechnology company listed stock exchange", "small biotechnology stocks Europe",
    # Exchange-specific discovery queries. These are discovery leads, not complete exchange universes.
    "biotech stocks Toronto Stock Exchange TSX", "biotechnology TSX Venture Exchange TSXV",
    "Canadian clinical stage biotech TSX Venture", "biotech stocks London Stock Exchange LSE",
    "UK biotechnology AIM listed companies", "European biotech Euronext Paris Amsterdam",
    "German biotech Frankfurt Xetra listed", "Swiss biotech SIX Swiss Exchange listed",
    "Swedish biotech Nasdaq Stockholm listed", "Danish biotech Nasdaq Copenhagen listed",
    "Norwegian biotech Oslo Bors listed", "Finnish biotech Nasdaq Helsinki listed",
    "Australian biotech ASX listed clinical stage", "New Zealand biotech NZX listed",
    "Japanese biotech Tokyo Stock Exchange listed", "Korean biotech KOSDAQ listed",
    "Hong Kong biotech HKEX listed company", "Singapore biotech SGX listed",
    "Indian biotech NSE BSE listed pharmaceutical company",
    "Brazil biotech B3 listed company", "South African biotech JSE listed",
    "TSX Venture biotechnology clinical stage company Canada",
    "AIM listed biotech clinical stage company UK",
    "Euronext biotech clinical stage listed company Europe",
    "Nasdaq Stockholm biotechnology therapeutics company",
    "Nasdaq Copenhagen biotech therapeutics company",
    "Oslo Bors biotechnology company clinical",
    "SIX Swiss Exchange biotech therapeutics company",
    "ASX listed biotechnology therapeutics company Australia",
    "Tokyo Stock Exchange biotechnology drug development company",
    "KOSDAQ clinical stage biotechnology company Korea",
    "HKEX biotechnology clinical stage company Hong Kong",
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
    "equity purchase agreement": "Equity-purchase facility language",
    "committed equity facility": "Committed-equity facility language",
    "equity distribution agreement": "Equity-distribution / possible ATM language",
    "warrant inducement": "Warrant-inducement transaction language",
    "exchange agreement": "Exchange / restructuring agreement language",
    "convertible preferred": "Convertible-preferred language",
    "share purchase facility": "Share-purchase facility language",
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


def _valid_discovery_symbol(symbol):
    """Accept common international Yahoo suffixes while rejecting indices/derivatives."""
    symbol = str(symbol or "").strip().upper()
    if not symbol or len(symbol) > 24 or any(ch in symbol for ch in "^/ "):
        return False
    # Yahoo uses dots for exchange suffixes (e.g. ABC.TO, XYZ.L, ABC.AX).
    # Permit one suffix separator, but reject malformed or repeated separators.
    if symbol.count(".") > 1 or symbol.startswith(".") or symbol.endswith("."):
        return False
    return bool(re.fullmatch(r"[A-Z0-9-]+(?:\.[A-Z0-9-]+)?", symbol))


def _discovery_json(url, params=None, headers=None, attempts=3):
    last_exc = None
    for attempt in range(attempts):
        try:
            return get_json(url, params=params, headers=headers)
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < attempts:
                time.sleep(1.0 * (attempt + 1))
    raise last_exc


def _parse_nasdaq_trader_directory(text, source_name):
    """Parse Nasdaq Trader pipe-delimited symbol directories safely."""
    rows = []
    reader = csv.DictReader(io.StringIO(text), delimiter="|")
    for item in reader:
        if not item:
            continue
        symbol = str(item.get("Symbol") or item.get("ACT Symbol") or item.get("Nasdaq Symbol") or "").strip().upper()
        name = str(item.get("Security Name") or "").strip()
        if not symbol or symbol.startswith("File Creation Time"):
            continue
        if str(item.get("Test Issue", "N")).strip().upper() == "Y":
            continue
        if str(item.get("ETF", "N")).strip().upper() == "Y":
            continue
        if not _valid_discovery_symbol(symbol):
            continue
        # Keep operating-company ordinary equity; exclude listed derivatives and fund units.
        security = name.lower()
        excluded = (
            "warrant", "right", "unit", "preferred", "depositary receipt",
            "senior note", "debenture", "bond", "etf", "exchange traded",
            "when-issued", "when distributed", "subscription receipt",
            "contingent value", "purchase contract", "capital security",
        )
        if any(term in security for term in excluded):
            continue
        common_equity = any(term in security for term in (
            "common stock", "common shares", "ordinary shares", "ordinary share",
            "american depositary shares", "american depositary share",
            "ordinary shares represented", "class a shares", "class b shares",
        ))
        if not common_equity:
            continue
        rows.append((symbol, name, source_name))
    return rows


BIOTECH_NAME_TERMS = (
    "biotech", "biopharma", "biopharmaceutical", "biotechnology",
    "therapeutics", "pharmaceutical", "pharma", "genomics", "gene therapy",
    "cell therapy", "immunotherapy", "immuno-oncology", "biosciences",
    "bioscience", "biologics", "rna therapeutics", "oncology",
    "neurotherapeutics", "life sciences", "molecular therapeutics",
)
NON_BIOTECH_NAME_GUARDS = (
    "biofuel", "bioenergy", "biomass", "biodegradable", "biopolymer",
    "biometric", "biometrics", "biotech equipment",
)


def _looks_like_biotech_company(name):
    value = str(name or "").lower()
    if any(term in value for term in NON_BIOTECH_NAME_GUARDS):
        return False
    return any(term in value for term in BIOTECH_NAME_TERMS)


INTERNATIONAL_SUFFIX_MARKETS = {
    ".TO": "Canada TSX", ".V": "Canada TSXV", ".CN": "Canada CSE",
    ".L": "United Kingdom LSE", ".IL": "United Kingdom AIM/International",
    ".PA": "France Euronext Paris", ".AS": "Netherlands Euronext Amsterdam",
    ".BR": "Belgium Euronext Brussels", ".DE": "Germany Xetra/Frankfurt",
    ".F": "Germany Frankfurt", ".SW": "Switzerland SIX",
    ".ST": "Sweden Nasdaq Stockholm", ".CO": "Denmark Nasdaq Copenhagen",
    ".OL": "Norway Oslo", ".HE": "Finland Nasdaq Helsinki",
    ".AX": "Australia ASX", ".NZ": "New Zealand NZX",
    ".T": "Japan Tokyo", ".KS": "South Korea KRX", ".KQ": "South Korea KOSDAQ",
    ".HK": "Hong Kong HKEX", ".SI": "Singapore SGX",
    ".NS": "India NSE", ".BO": "India BSE", ".SA": "Brazil B3",
    ".JO": "South Africa JSE", ".MX": "Mexico BMV",
}

def _international_market_for_symbol(symbol):
    symbol = str(symbol or "").upper()
    for suffix, market in INTERNATIONAL_SUFFIX_MARKETS.items():
        if symbol.endswith(suffix):
            return market
    return ""

def _parse_asx_listed_companies(text):
    """Tolerant parser for ASX's downloadable listed-company CSV variants."""
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;|\t")
    except csv.Error:
        dialect = csv.excel
    lines = [line for line in text.splitlines() if line.strip()]
    # ASX files can include a preamble before the actual header row.
    header_idx = 0
    for i, line in enumerate(lines[:30]):
        low = line.lower()
        if ("asx code" in low or "company name" in low) and ("," in line or ";" in line or "|" in line):
            header_idx = i
            break
    reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])), dialect=dialect)
    parsed = []
    for item in reader:
        norm = {str(k or "").replace("\ufeff", "").strip().lower(): str(v or "").strip() for k, v in item.items()}
        code = norm.get("asx code") or norm.get("asx code ") or norm.get("code") or norm.get("ticker") or norm.get("symbol")
        name = norm.get("company name") or norm.get("company name ") or norm.get("name") or norm.get("issuer") or ""
        industry = " ".join(v for k, v in norm.items() if "industry" in k or "sector" in k).lower()
        if code:
            parsed.append((code.upper(), name, industry))
    return parsed

def _is_international_symbol(symbol):
    return bool(_international_market_for_symbol(symbol))

def _market_for_candidate(symbol, sources=None):
    market = _international_market_for_symbol(symbol)
    if market:
        return market
    sources = sources or ""
    if "ASX official" in sources:
        return "Australia ASX"
    if "NASDAQ" in sources or "Nasdaq" in sources or symbol in SEEDS or symbol in ("ICU", "CRVO"):
        return "United States"
    return "Unclassified / needs exchange verification"

def select_candidate_pools(found):
    """Keep international discoveries from being crowded out by the US candidate queue."""
    domestic_ordered, international_ordered = {}, {}
    for symbol in SEEDS:
        if symbol in found and not _is_international_symbol(symbol):
            domestic_ordered[symbol] = found[symbol]
    for symbol in ("ICU", "CRVO"):
        if symbol in found and not _is_international_symbol(symbol):
            domestic_ordered[symbol] = found[symbol]
    for symbol, name in found.items():
        if _is_international_symbol(symbol):
            international_ordered.setdefault(symbol, name)
        else:
            domestic_ordered.setdefault(symbol, name)

    domestic_selected = list(domestic_ordered.items())[:max(0, MAX_CANDIDATES)]
    international_selected = list(international_ordered.items())[:max(0, INTERNATIONAL_MAX_CANDIDATES)]
    selected = dict(domestic_selected + international_selected)
    stats = {
        "domestic_candidate_pool": len(domestic_ordered),
        "international_candidate_pool": len(international_ordered),
        "domestic_included": len(domestic_selected),
        "international_included": len(international_selected),
        "domestic_truncated": max(0, len(domestic_ordered) - len(domestic_selected)),
        "international_truncated": max(0, len(international_ordered) - len(international_selected)),
    }
    return selected, stats


def discover_candidates():
    """Discover a changing US-listed biotech universe plus Yahoo-surfaced foreign listings.

    Nasdaq Trader's official symbol directories provide a broad, refreshed US
    exchange universe. Company-name screening is deliberately a discovery lead,
    not a verified industry classification. Yahoo search remains an optional
    international supplement; curated seeds remain a backstop.
    """
    found, warnings, sources = {}, [], defaultdict(set)
    stats = {
        "nasdaq_rows": 0, "nasdaq_matches": 0, "nasdaq_trader_rows": 0,
        "nasdaq_trader_matches": 0, "otherlisted_rows": 0,
        "otherlisted_matches": 0, "yahoo_queries_ok": 0, "yahoo_quotes": 0,
        "yahoo_matches": 0, "yahoo_equity_type_matches": 0, "yahoo_suffixed_name_matches": 0, "seed_count": len(SEEDS),
        "international_suffix_matches": 0, "dynamic_unique": 0, "asx_rows": 0, "asx_matches": 0,
        "international_markets": {}, "international_source_matches": 0,
        "international_candidate_pool": 0, "domestic_candidate_pool": 0,
        "international_included": 0, "domestic_included": 0,
        "international_truncated": 0, "domestic_truncated": 0,
    }

    # Official daily Nasdaq Trader directories; unlike the prior screener endpoint,
    # these are downloadable reference files with explicit security-type fields.
    directory_sources = (
        ("https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt", "NASDAQ Trader: Nasdaq-listed"),
        ("https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt", "NASDAQ Trader: other US exchanges"),
    )
    for url, source_label in directory_sources:
        try:
            text = get_text(url, headers=NASDAQ_HEADERS)
            parsed = _parse_nasdaq_trader_directory(text, source_label)
            if "nasdaqlisted" in url:
                stats["nasdaq_trader_rows"] = max(0, text.count("\n") - 2)
            else:
                stats["otherlisted_rows"] = max(0, text.count("\n") - 2)
            for symbol, name, label in parsed:
                if _looks_like_biotech_company(name):
                    found.setdefault(symbol, name.split(" - ")[0] or name)
                    sources[symbol].add(label)
                    if "Nasdaq-listed" in label:
                        stats["nasdaq_trader_matches"] += 1
                    else:
                        stats["otherlisted_matches"] += 1
        except Exception as exc:
            warnings.append(f"{source_label} directory failed: {str(exc)[:220]}")

    # Retain Nasdaq screener as a secondary source and for additional company metadata.
    for exchange in ("nasdaq", "nyse", "amex"):
        try:
            data = _discovery_json(
                "https://api.nasdaq.com/api/screener/stocks",
                {"tableonly": "true", "limit": "5000", "offset": "0", "download": "true", "exchange": exchange},
                NASDAQ_HEADERS,
            )
            rows = data.get("data", {}).get("rows", []) or []
            stats["nasdaq_rows"] += len(rows)
            for item in rows:
                symbol = str(item.get("symbol") or "").strip().upper()
                name = str(item.get("name") or symbol)
                desc = " ".join(str(item.get(k) or "") for k in ("name", "industry", "sector")).lower()
                if _valid_discovery_symbol(symbol) and (
                    _looks_like_biotech_company(name) or any(
                        term in desc for term in ("biotech", "biopharma", "biopharmaceutical",
                                                  "pharmaceutical", "therapeutics", "gene therapy",
                                                  "cell therapy", "genomics", "bioscience")
                    )
                ):
                    found.setdefault(symbol, name)
                    sources[symbol].add(f"NASDAQ screener:{exchange.upper()}")
                    stats["nasdaq_matches"] += 1
        except Exception as exc:
            warnings.append(f"{exchange} screener failed after retries: {str(exc)[:220]}")

    # Official ASX listed-company CSV: parse format variants and count biotech leads.
    try:
        asx_text = get_text("https://www.asx.com.au/asx/research/ASXListedCompanies.csv", headers=UA)
        parsed_asx = _parse_asx_listed_companies(asx_text)
        stats["asx_rows"] = len(parsed_asx)
        for code_asx, name, industry in parsed_asx:
            symbol = f"{code_asx}.AX"
            if _valid_discovery_symbol(symbol) and (
                _looks_like_biotech_company(name) or any(t in industry for t in ("pharmaceutical", "biotechnology", "life sciences", "medical"))
            ):
                found.setdefault(symbol, name or symbol)
                sources[symbol].add("ASX official listed-company CSV")
                stats["asx_matches"] += 1
                stats["international_source_matches"] += 1
                stats["international_markets"]["Australia ASX"] = stats["international_markets"].get("Australia ASX", 0) + 1
        if not parsed_asx:
            warnings.append("ASX CSV downloaded but header/rows could not be parsed; no ASX coverage claim is made")
    except Exception as exc:
        stats["asx_rows"] = 0
        stats["asx_matches"] = 0
        warnings.append(f"ASX official listed-company CSV unavailable: {str(exc)[:180]}")

    # Yahoo Finance search supplements the US directories with foreign exchange suffixes.
    for term in DISCOVERY_TERMS:
        try:
            data = _discovery_json(
                "https://query1.finance.yahoo.com/v1/finance/search",
                {"q": term, "quotesCount": 50, "newsCount": 0},
            )
            stats["yahoo_queries_ok"] += 1
            quotes = data.get("quotes", []) or []
            stats["yahoo_quotes"] += len(quotes)
            for quote in quotes:
                symbol = str(quote.get("symbol") or "").upper()
                quote_type = str(quote.get("quoteType") or "").strip().upper()
                type_display = str(quote.get("typeDisp") or "").strip().lower()
                company_name = quote.get("shortname") or quote.get("longname") or quote.get("name") or symbol
                # Yahoo sometimes omits quoteType but supplies typeDisp; for suffixed
                # symbols accept only a clear equity label OR a biotech company name.
                is_equity = quote_type == "EQUITY" or "equity" in type_display
                is_suffixed_biotech = "." in symbol and _looks_like_biotech_company(company_name)
                if _valid_discovery_symbol(symbol) and (is_equity or is_suffixed_biotech):
                    if is_equity:
                        stats["yahoo_equity_type_matches"] += 1
                    elif is_suffixed_biotech:
                        stats["yahoo_suffixed_name_matches"] += 1
                    found.setdefault(symbol, company_name)
                    sources[symbol].add(f"Yahoo search:{term}")
                    stats["yahoo_matches"] += 1
                    market = _international_market_for_symbol(symbol)
                    if market:
                        stats["international_suffix_matches"] += 1
                        stats["international_source_matches"] += 1
                        stats["international_markets"][market] = stats["international_markets"].get(market, 0) + 1
        except Exception as exc:
            warnings.append(f"Yahoo discovery '{term}' failed after retries: {str(exc)[:220]}")
        time.sleep(0.12)

    dynamic_unique_before_seeds = len(found)
    for symbol in SEEDS:
        found.setdefault(symbol, symbol)
        sources[symbol].add("Curated seed list")
    for symbol, name in (("ICU", "SeaStar Medical Holding Corporation"), ("CRVO", "CervoMed Inc.")):
        found.setdefault(symbol, name)
        sources[symbol].add("Portfolio watchlist")

    stats["dynamic_unique"] = dynamic_unique_before_seeds
    stats["nasdaq_matches"] += stats["nasdaq_trader_matches"] + stats["otherlisted_matches"]

    # Split candidate pools BEFORE applying limits so US listings cannot crowd out
    # international discoveries.
    found, pool_stats = select_candidate_pools(found)
    stats.update(pool_stats)

    global DISCOVERY_META, DISCOVERY_STATS
    DISCOVERY_META = {sym: "; ".join(sorted(srcs)) for sym, srcs in sources.items()}
    DISCOVERY_STATS = stats
    if dynamic_unique_before_seeds == 0:
        warnings.append(
            "CRITICAL: All dynamic discovery sources returned zero biotech candidates. "
            "Report is seed-list dominated; inspect directory/source errors before relying on universe coverage."
        )
    elif stats["nasdaq_trader_matches"] == 0 and stats["otherlisted_matches"] == 0 and stats["yahoo_matches"] == 0:
        warnings.append(
            "WARNING: No Nasdaq Trader or Yahoo discovery matches; only Nasdaq screener candidates supplement the seed list."
        )
    return found, warnings

def load_scan_history():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_scan_history(rows, timestamp):
    os.makedirs(STATE_DIR, exist_ok=True)
    previous = load_scan_history()
    current = {str(r.get("Ticker", "")).upper() for r in rows if r.get("Ticker")}
    current.discard("")
    prior = set(previous.get("tickers", []))
    # First run is a baseline, not a false claim that every tracked ticker is new.
    is_baseline = not bool(previous.get("initialized"))
    new_tickers = [] if is_baseline else sorted(current - prior)
    for row in rows:
        ticker = str(row.get("Ticker", "")).upper()
        row["Newly Discovered Since Previous Scan"] = "YES" if ticker in new_tickers else "NO"
        row["Discovery First Seen"] = previous.get("first_seen", {}).get(ticker, timestamp[:10])
    first_seen = dict(previous.get("first_seen", {}))
    for ticker in current:
        first_seen.setdefault(ticker, timestamp[:10])
    payload = {
        "initialized": True,
        "last_scan": timestamp,
        "tickers": sorted(current),
        "first_seen": first_seen,
    }
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return new_tickers, is_baseline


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
    """Select the newest unrestricted cash fact by filing date, then period end.

    This avoids allowing an older filing with a later comparative period sort key
    to override the most recently filed balance-sheet disclosure. Restricted cash
    is deliberately excluded. Only standard, entity-wide XBRL facts are used.
    """
    rows = _sec_units_rows(facts, ["CashAndCashEquivalentsAtCarryingValue"], instant=True)
    if not rows:
        return None
    eligible = [r for r in rows if r.get("form") in {"10-Q", "10-K", "20-F", "40-F", "6-K", "8-K"}]
    if eligible:
        rows = eligible
    rows.sort(key=lambda x: (x.get("filed", ""), x.get("end", "")))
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


def latest_share_count_evidence(facts):
    """Select comparable SEC share facts; never treat weighted-average shares as a cap table."""
    tags = {
        "EntityCommonStockSharesOutstanding": "Latest reported basic shares outstanding",
        "WeightedAverageNumberOfSharesOutstandingBasic": "Weighted-average basic shares",
        "WeightedAverageNumberOfDilutedSharesOutstanding": "Weighted-average diluted shares",
    }
    allowed_forms = {"10-Q", "10-K", "20-F", "40-F", "6-K"}
    out = {}
    for tag, label in tags.items():
        rows = []
        for taxonomy in facts.get("facts", {}).values():
            fact = taxonomy.get(tag, {})
            for unit, values in fact.get("units", {}).items():
                if unit.lower() not in {"shares", "share"}:
                    continue
                for item in values:
                    if not item.get("end") or item.get("val") is None:
                        continue
                    instant = tag == "EntityCommonStockSharesOutstanding"
                    if instant and item.get("start"):
                        continue
                    if not instant and not item.get("start"):
                        continue
                    if item.get("form") not in allowed_forms:
                        continue
                    if item.get("filed") and item["filed"] < item["end"]:
                        continue
                    rows.append(dict(item, _tag=tag, _unit=unit))
        if not rows:
            out[label] = None
            continue
        # Most recently filed valid fact, then most recent period end.
        rows.sort(key=lambda x: (x.get("filed", ""), x.get("end", "")))
        out[label] = rows[-1]

    basic = out.get("Latest reported basic shares outstanding")
    weighted_basic = out.get("Weighted-average basic shares")
    diluted = out.get("Weighted-average diluted shares")
    today = date.today()

    def age_days(item):
        try:
            return (today - date.fromisoformat(item["end"])).days
        except Exception:
            return None

    def safe_num(item):
        try:
            value = float(item.get("val")) if item else None
            return value if value is not None and value > 0 else None
        except (TypeError, ValueError):
            return None

    bval, dval = safe_num(basic), safe_num(diluted)
    b_age, d_age = age_days(basic) if basic else None, age_days(diluted) if diluted else None
    period_gap = None
    if basic and diluted:
        try:
            period_gap = abs((date.fromisoformat(basic["end"]) - date.fromisoformat(diluted["end"])).days)
        except Exception:
            pass
    comparable = period_gap is not None and period_gap <= 120
    ratio = (dval / bval) if bval and dval and comparable else None
    issues = []
    if not basic:
        issues.append("NO_BASIC_SHARE_FACT")
    if b_age is not None and b_age > 550:
        issues.append("BASIC_SHARE_FACT_STALE_OVER_550D")
    if d_age is not None and d_age > 550:
        issues.append("DILUTED_WEIGHTED_AVERAGE_STALE_OVER_550D")
    if basic and diluted and not comparable:
        issues.append("BASIC_AND_DILUTED_PERIODS_NOT_COMPARABLE")
    if ratio is not None and (ratio > 5 or ratio < 0.25):
        issues.append("BASIC_VS_DILUTED_SCALE_CONFLICT_REVIEW")
    if bval is not None and bval > 100_000_000_000:
        issues.append("BASIC_SHARES_IMPLAUSIBLY_HIGH_REVIEW")
    if dval is not None and dval > 100_000_000_000:
        issues.append("DILUTED_SHARES_IMPLAUSIBLY_HIGH_REVIEW")

    return {
        "Latest Basic Shares Outstanding": bval,
        "Basic Shares Report Date": basic.get("end") if basic else None,
        "Basic Shares Filing Date": basic.get("filed") if basic else None,
        "Basic Shares Filing Form": basic.get("form") if basic else None,
        "Basic Shares Filing Accession": basic.get("accn") if basic else None,
        "Weighted Average Basic Shares": safe_num(weighted_basic),
        "Basic Weighted Average Period End": weighted_basic.get("end") if weighted_basic else None,
        "Weighted Average Diluted Shares": dval,
        "Diluted Shares Period End": diluted.get("end") if diluted else None,
        "Diluted Shares Filing Date": diluted.get("filed") if diluted else None,
        "Diluted Shares Filing Form": diluted.get("form") if diluted else None,
        "Diluted Shares Age Days": d_age,
        "Basic Shares Age Days": b_age,
        "Basic to Diluted Weighted Average Ratio": ratio,
        "Share Count Comparable Periods": "YES" if comparable else "NO",
        "Share Count Quality Flags": "; ".join(issues) if issues else "NO AUTOMATED DATE/SCALE FLAGS",
        "Share Count Evidence Status": (
            "REPORTED BASIC SHARE FACT FOUND — not fully diluted; warrants/options/convertibles/ATM still require reconciliation"
            if basic else "NO STANDARD BASIC SHARE FACT FOUND — inspect latest filing manually"
        ),
        "Fully Diluted Shares Status V29": "NOT VERIFIED — weighted-average diluted EPS shares are not a point-in-time fully diluted capitalization table",
    }

def financials_from_facts(facts):
    liquid = latest_liquid_resources(facts)
    share_evidence = latest_share_count_evidence(facts)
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
        **share_evidence,
        "SEC cash USD": cash_value,
        "SEC short-term investments USD": liquid["investment_value"],
        "SEC liquid resources USD": liquid_value,
        "Cash composition": liquid["liquid_composition"],
        "Cash date": cash_date, "Cash filed date": cash_filed,
        "Cash age days": cash_age, "Latest burn quarter end": burn_date,
        "Burn data age days": burn_age, "Quarterly CFO average USD": avg_flow,
        "Quarters used for burn": len(flows), "Runway months": runway,
        "Cash freshness": freshness,
        "Cash data quality": (
            "CURRENT — latest available unrestricted cash fact is within 180 days"
            if cash_fresh else
            "STALE/INCOMPLETE — do not use as current liquidity; inspect latest filing manually"
        ),
        "Cash fact filing form": cash.get("form") if cash else None,
        "Cash fact accession": cash.get("accn") if cash else None,
        "Cash fact source tag": cash.get("_tag") if cash else None,
        "Operating cash-flow status": ("POSITIVE AVERAGE CFO — runway not applicable" if cash_generating else "VARIABLE CFO — simple runway suppressed" if variable_cfo else "NEGATIVE AVERAGE CFO — runway is an estimate"),
        "Quarterly CFO history": " | ".join(f"{q['end']}:{q['val']:.0f}" for q in latest4),
    }


def _instrument_extract(text, filing_date, form, accession=""):
    """Extract instrument-related text leads with narrower context; never sum as cap-table data."""
    out = []
    patterns = [
        ("PRE_FUNDED_WARRANT", r"([\d,]{3,})\s+pre-funded warrants"),
        ("WARRANT_SHARES", r"(?:up to\s+)?([\d,]{3,})\s+(?:shares of )?(?:common stock )?issuable upon (?:the )?exercise of (?:the )?(?:pre-funded )?warrants"),
        ("WARRANT_COUNT", r"([\d,]{3,})\s+warrants(?: to purchase| exercisable for)?"),
        ("ATM_CAPACITY", r"(?:at-the-market|at the market|sales agreement).{0,220}?(?:up to|aggregate amount of|maximum aggregate offering price of)\s*\$?([\d,]+(?:\.\d+)?)\s*(million|billion)?"),
        ("CONVERTIBLE_PRINCIPAL", r"(?:convertible.{0,100}(?:principal amount|aggregate principal)|(?:principal amount|aggregate principal amount).{0,100}convertible)\s+of?\s*\$?([\d,]+(?:\.\d+)?)\s*(million|billion)?"),
        ("OPTION_OR_RSUs", r"([\d,]{3,})\s+(?:stock options|options to purchase|restricted stock units|RSUs)"),
        ("OFFERING_SHARES", r"([\d,]{3,})\s+(?:shares of )?common stock.{0,100}(?:offering|purchase agreement|underwritten offering|registered direct)"),
    ]
    for kind, pattern in patterns:
        for m in list(re.finditer(pattern, text, flags=re.I))[:12]:
            raw = m.group(1)
            excerpt = text[max(0, m.start()-260):min(len(text), m.end()+360)]
            amount = None
            try:
                amount = float(raw.replace(',', ''))
                unit = (m.group(2) or '').lower() if m.lastindex and m.lastindex >= 2 else ''
                if unit == 'million': amount *= 1_000_000
                elif unit == 'billion': amount *= 1_000_000_000
            except (TypeError, ValueError):
                pass
            out.append({"type": kind, "raw_value": raw, "numeric_value": amount,
                        "filing_date": filing_date, "form": form,
                        "accession": accession, "excerpt": excerpt[:620],
                        "status": "TEXT_LEAD_ONLY — not verified outstanding, unexpired, unused or incremental"})
    return out

def _audit_instrument_evidence(row):
    """Deduplicate repeated filing mentions for display; do not sum them as instruments."""
    structured = row.get("Structured Instrument Leads", []) or []
    # Stable mention key includes type/value and a normalized excerpt fingerprint.
    # Same numeric amount in a different filing is retained as a repeated disclosure,
    # not treated as proof of a second instrument.
    unique, seen = [], set()
    for item in structured:
        excerpt = re.sub(r"\s+", " ", str(item.get("excerpt", "")).lower())
        fingerprint = re.sub(r"[^a-z0-9]", "", excerpt[:240])[:160]
        key = (item.get("type"), item.get("raw_value"), fingerprint)
        if key not in seen:
            seen.add(key); unique.append(item)
    by_type = {}
    for item in unique:
        by_type.setdefault(item.get("type"), []).append(item)
    row["Instrument Mention Count Raw"] = len(structured)
    row["Unique Instrument Mention Count"] = len(unique)
    row["Repeated Disclosure Mentions Removed"] = max(0, len(structured)-len(unique))
    row["Warrant Lead Count"] = len(by_type.get("WARRANT_SHARES", [])) + len(by_type.get("WARRANT_COUNT", [])) + len(by_type.get("PRE_FUNDED_WARRANT", []))
    row["Pre-funded Warrant Lead Count"] = len(by_type.get("PRE_FUNDED_WARRANT", []))
    row["ATM Capacity Leads"] = "; ".join(f"${x['numeric_value']:,.0f} ({x['filing_date']} {x['form']})" for x in by_type.get("ATM_CAPACITY", []) if x.get("numeric_value") is not None) or "No numeric ATM capacity parsed — NOT proof of no ATM"
    row["Convertible Principal Leads"] = "; ".join(f"${x['numeric_value']:,.0f} ({x['filing_date']} {x['form']})" for x in by_type.get("CONVERTIBLE_PRINCIPAL", []) if x.get("numeric_value") is not None) or "No numeric convertible principal parsed — NOT proof of no converts"
    row["Offering Share Leads"] = "; ".join(f"{x['numeric_value']:,.0f} shares ({x['filing_date']} {x['form']})" for x in by_type.get("OFFERING_SHARES", []) if x.get("numeric_value") is not None) or "No numeric offering share count parsed"
    row["Instrument Lead Types"] = ", ".join(sorted(by_type)) or "No structured instrument lead parsed"
    row["Warrant Mention Leads"] = len(by_type.get("WARRANT_SHARES", [])) + len(by_type.get("WARRANT_COUNT", [])) + len(by_type.get("PRE_FUNDED_WARRANT", []))
    row["ATM Mention Leads"] = len(by_type.get("ATM_CAPACITY", []))
    row["Convertible Mention Leads"] = len(by_type.get("CONVERTIBLE_PRINCIPAL", []))
    row["Option RSU Mention Leads"] = len(by_type.get("OPTION_OR_RSUs", []))
    row["Offering Share Mention Leads"] = len(by_type.get("OFFERING_SHARES", []))
    row["Potential Dilution Calculation"] = "NOT CALCULATED — text mentions can be expired, exercised, amended, duplicated, capacity-only or historical"
    row["V29 Dilution Review Priority"] = "HIGH — one or more instrument text leads require filing-level reconciliation" if unique else "UNKNOWN — no parsed leads is not proof of no dilution"
    row["Instrument Reconciliation Status"] = "NOT RECONCILED — unique text mentions are not necessarily unique or outstanding instruments"
    row["Fully Diluted Shares Status"] = "NOT VERIFIED — latest basic shares plus outstanding warrants, converts, options/RSUs and ATM issuances not reconciled"
    row["Dilution Audit Status"] = "PARTIAL EXTRACTION ONLY" if unique else "NO INSTRUMENT LEADS FOUND — NOT PROOF OF ZERO DILUTION"
    row["ATM Capacity vs Usage Status"] = "NOT VERIFIED — capacity, actual sales, remaining availability and post-period activity require agreement + prospectus supplement + latest 10-Q/10-K reconciliation"
    row["Warrant Outstanding Status"] = "NOT VERIFIED — confirm exercise, expiry, cancellation, cashless exercise, repricing and outstanding balance"
    row["Convertible Status"] = "NOT VERIFIED — confirm principal outstanding, conversion price/reset, maturity, repayment and shares issued"
    row["Dilution Audit Detail"] = " || ".join(f"{x.get('filing_date')} {x.get('form')} {x.get('type')} {x.get('raw_value')}: {x.get('excerpt','')[:360]}" for x in unique[:30])
    row["Unique Instrument Mention Types"] = "; ".join(sorted(by_type))


def sec_company_filing_data(cik, max_filings=20):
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
            result["Structured Instrument Leads"].extend(_instrument_extract(text, filing_date, form, accession))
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
        seen_transactions = set()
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
                    tx_date = tx.findtext('./transactionDate/value') or filed
                    security = tx.findtext('./securityTitle/value') or "common stock"
                    try:
                        shares_num = float(shares or 0)
                        price_num = float(price or 0)
                        value = shares_num * price_num
                    except (TypeError, ValueError):
                        shares_num, price_num, value = 0.0, 0.0, 0.0
                    # Amendments can repeat the same economic transaction. Count unique
                    # owner/date/security/share/price tuples, not filing rows.
                    tx_key = (owner.lower(), tx_date, security.lower(), round(shares_num, 6), round(price_num, 6), code)
                    if tx_key in seen_transactions:
                        continue
                    seen_transactions.add(tx_key)
                    purchases += 1
                    total_usd += value
                    evidence.append(f"{tx_date}: {owner} Form 4 P-code purchase; approx. ${value:,.0f}")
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


def _asx_company_code(symbol):
    """Return the local ASX code from a Yahoo-style .AX symbol."""
    s = str(symbol or "").upper()
    return s[:-3] if s.endswith(".AX") else ""

def _extract_asx_announcement_links(html_text, max_items=50, expected_code=""):
    """Extract issuer-specific ASX announcement links from rendered/API HTML.

    ASX may return a generic shell page to unauthenticated requests. Such a page
    is deliberately rejected unless the issuer code is present in the result
    content and at least one announcement/document link is found.
    """
    out, seen = [], set()
    page = html_text or ""
    code = str(expected_code or "").upper().strip()
    # Use the standard library parser to avoid brittle regex-only HTML handling.
    from html.parser import HTMLParser
    class AnchorParser(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.href = None
            self.parts = []
            self.items = []
        def handle_starttag(self, tag, attrs):
            if tag.lower() == "a":
                self.href = dict(attrs).get("href")
                self.parts = []
        def handle_data(self, data):
            if self.href is not None:
                self.parts.append(data)
        def handle_endtag(self, tag):
            if tag.lower() == "a" and self.href is not None:
                self.items.append((self.href, " ".join(self.parts)))
                self.href = None
                self.parts = []
    parser = AnchorParser()
    try:
        parser.feed(page)
    except Exception:
        return []
    for href, raw_title in parser.items:
        title = re.sub(r"\s+", " ", html.unescape(raw_title or "")).strip()
        href = html.unescape(str(href or "")).strip()
        if not title or not href or href.startswith(("javascript:", "#")):
            continue
        full = requests.compat.urljoin("https://www.asx.com.au", href)
        low = (title + " " + full).lower()
        if not any(x in low for x in (".pdf", "asxpdf", "displayannouncement", "announcement", "document")):
            continue
        if code and code not in (title + " " + full + " " + page[:250000]).upper():
            continue
        key = (title.lower(), full)
        if key in seen:
            continue
        seen.add(key)
        out.append({"title": title[:240], "url": full})
        if len(out) >= max_items:
            break
    return out

def _pdf_text_from_bytes(content):
    """Extract text from a PDF; return a diagnostic string on failure."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(content), strict=False)
        chunks = []
        for page in reader.pages[:24]:
            chunks.append(page.extract_text() or "")
        return "\n".join(chunks)
    except Exception:
        return ""

def _asx_parse_appendix4c(text):
    """Conservative Appendix 4C parser; values are in AUD thousands."""
    clean = re.sub(r"[ \t]+", " ", (text or "").replace("\u00a0", " "))
    clean = re.sub(r"\n+", "\n", clean)
    # PDF extraction often places a row's numeric columns before/after labels.
    # Accept only a value immediately following a recognisable exact label.
    patterns = [
        ("cash_end_quarter_aud_thousands", r"(?:4\.6\s*)?cash and cash equivalents at end of quarter\s*(?:\$\s*)?(-?\(?\d[\d,]*(?:\.\d+)?\)?)"),
        ("net_operating_cashflow_quarter_aud_thousands", r"(?:1\.9\s*)?net cash from\s*/?\s*\(?used in\)?\s*operating activities\s*(?:\$\s*)?(-?\(?\d[\d,]*(?:\.\d+)?\)?)"),
    ]
    found = {}
    for key, pattern in patterns:
        m = re.search(pattern, clean, re.I)
        if m:
            raw = m.group(1).replace(",", "").replace("(", "-").replace(")", "")
            try:
                found[key] = float(raw)
            except ValueError:
                pass
    return found


def _extract_asx_announcement_rows(html_text, expected_code, max_items=80):
    """Parse ASX announcements.api result table by exact issuer-code cell.

    Unlike the old anchor-only parser, this inspects table rows: the ticker,
    headline and document link are separate cells on the public ASX results page.
    Generic navigation links and rows for other issuers are ignored.
    """
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html_text or "", "html.parser")
    except Exception:
        return []
    code = str(expected_code or "").strip().upper()
    out, seen = [], set()
    for tr in soup.find_all("tr"):
        cells = tr.find_all(["td", "th"], recursive=False)
        if not cells:
            continue
        cell_texts = [re.sub(r"\\s+", " ", c.get_text(" ", strip=True)).strip() for c in cells]
        if not any(t.upper() == code for t in cell_texts):
            continue
        anchors = tr.find_all("a", href=True)
        for a in anchors:
            title = re.sub(r"\\s+", " ", a.get_text(" ", strip=True)).strip()
            href = html.unescape(str(a.get("href") or "")).strip()
            if not href or href.startswith(("javascript:", "#")):
                continue
            full = requests.compat.urljoin("https://www.asx.com.au", href)
            # ASX document links can be CDN/API links without a .pdf suffix.
            if not any(k in (full + " " + title).lower() for k in
                       (".pdf", "document", "announcement", "displayannouncement", "file/")):
                continue
            if not title:
                title = next((t for t in cell_texts if t and t.upper() != code), "")
            key = (title.lower(), full)
            if key not in seen:
                seen.add(key)
                out.append({"title": title[:240] or "ASX announcement document", "url": full})
            if len(out) >= max_items:
                return out
    return out

def asx_local_filing_enrichment(symbol, max_pdfs=8):
    """Collect issuer-specific ASX announcements and extract quarterly cash evidence.

    Tries the ASX issuer route and public announcement search routes. A generic
    ASX shell page is never counted as a successful issuer lookup. PDF downloads,
    parse failures and source URLs are separately recorded for auditability.
    """
    code = _asx_company_code(symbol)
    result = {
        "ASX Local Filing Status": "NOT RUN", "ASX Lookup Endpoint": "",
        "ASX Issuer Match Verified": "NO", "ASX Announcement Links Found": 0,
        "ASX Latest Announcement Headlines": "", "ASX Latest Relevant Filing": "",
        "ASX Latest Relevant Filing URL": "", "ASX Filing Documents Scanned": 0,
        "ASX PDF Downloads Successful": 0, "ASX PDF Text Extractions Successful": 0,
        "ASX PDF Extraction Diagnostics": "", "ASX Appendix 4C Cash AUD": None,
        "ASX Appendix 4C Net Operating Cashflow AUD": None,
        "ASX Appendix 4C Quarter Burn AUD": None,
        "ASX Appendix 4C Estimated Runway Months": None,
        "ASX Appendix 4C Evidence Status": "NOT FOUND",
        "ASX Appendix 4C Evidence Excerpt": "",
    }
    if not code:
        result["ASX Local Filing Status"] = "NOT AN ASX LISTING"
        return result
    headers = {**UA, "Referer": "https://www.asx.com.au/markets/trade-our-cash-market/announcements", "Accept": "text/html,application/xhtml+xml,application/pdf,*/*"}
    # The ASX issuer-specific route may be a JS shell. Fall back to the public
    # search result routes with the issuer code as a query filter.
    urls = [
        f"https://www.asx.com.au/markets/trade-our-cash-market/announcements.{code.lower()}",
        f"https://www.asx.com.au/markets/trade-our-cash-market/announcements.api?by={code}",
        f"https://www.asx.com.au/markets/trade-our-cash-market/announcements.spr?by={code}",
    ]
    links, errors = [], []
    for url in urls:
        try:
            resp = SESSION.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
            if resp.status_code >= 400:
                errors.append(f"{resp.status_code} {url.rsplit('/',1)[-1]}")
                continue
            # Current public ASX results render ticker/headline/document as
            # separate table cells; parse rows first, then legacy issuer pages.
            found = _extract_asx_announcement_rows(resp.text, expected_code=code, max_items=60)
            if not found:
                found = _extract_asx_announcement_links(resp.text, max_items=60, expected_code=code)
            if found:
                links = found
                result["ASX Lookup Endpoint"] = url
                result["ASX Issuer Match Verified"] = "YES"
                break
        except Exception as exc:
            errors.append(str(exc)[:100])
    result["ASX Announcement Links Found"] = len(links)
    if not links:
        result["ASX Local Filing Status"] = "NO ISSUER-SPECIFIC ANNOUNCEMENTS PARSED — ASX PAGE/API MAY REQUIRE DIFFERENT ACCESS"
        result["ASX PDF Extraction Diagnostics"] = "; ".join(errors[:4]) or "No issuer-specific PDF links returned; generic page rejected"
        return result
    result["ASX Latest Announcement Headlines"] = " | ".join(x["title"] for x in links[:15])
    relevant = []
    for item in links:
        low = item["title"].lower()
        if any(k in low for k in (
            "quarterly", "appendix 4c", "cash flow", "cashflow", "annual report",
            "half year", "financial report", "issued capital", "application for quotation",
            "unquoted securities", "placement", "entitlement offer", "prospectus",
            "warrant", "option", "convertible", "capital raising", "securities",
        )):
            relevant.append(item)
    result["ASX Latest Relevant Filing"] = relevant[0]["title"] if relevant else ""
    result["ASX Latest Relevant Filing URL"] = relevant[0]["url"] if relevant else ""
    docs = relevant[:max_pdfs]
    result["ASX Filing Documents Scanned"] = len(docs)
    diagnostics, extracted_docs = [], []
    for item in docs:
        try:
            pdf = SESSION.get(item["url"], headers=headers, timeout=REQUEST_TIMEOUT)
            pdf.raise_for_status()
            if not (pdf.content[:4] == b"%PDF" or "pdf" in pdf.headers.get("content-type", "").lower()):
                diagnostics.append(f"Not PDF: {item['title'][:70]}")
                continue
            result["ASX PDF Downloads Successful"] += 1
            extracted = _pdf_text_from_bytes(pdf.content)
            if extracted.strip():
                result["ASX PDF Text Extractions Successful"] += 1
                extracted_docs.append((item, extracted))
            else:
                diagnostics.append(f"PDF text empty/scanned: {item['title'][:70]}")
        except Exception as exc:
            diagnostics.append(f"PDF error {item['title'][:45]}: {str(exc)[:90]}")
    for item, extracted in extracted_docs:
        low = item["title"].lower()
        if any(k in low for k in ("appendix 4c", "cash flow", "cashflow", "quarterly")):
            vals = _asx_parse_appendix4c(extracted)
            cash = vals.get("cash_end_quarter_aud_thousands")
            op = vals.get("net_operating_cashflow_quarter_aud_thousands")
            if cash is not None:
                result["ASX Appendix 4C Cash AUD"] = cash * 1000.0
                result["ASX Appendix 4C Evidence Status"] = "LABEL-BASED PDF EXTRACTION — REVIEW ORIGINAL"
            if op is not None:
                result["ASX Appendix 4C Net Operating Cashflow AUD"] = op * 1000.0
                if op < 0:
                    result["ASX Appendix 4C Quarter Burn AUD"] = abs(op) * 1000.0
            if cash is not None and op is not None and op < 0 and cash > 0:
                result["ASX Appendix 4C Estimated Runway Months"] = round((cash / abs(op)) * 3, 1)
                result["ASX Appendix 4C Evidence Excerpt"] = re.sub(r"\s+", " ", extracted)[:2200]
                break
    result["ASX PDF Extraction Diagnostics"] = "; ".join(diagnostics[:8]) or "No PDF extraction errors recorded"
    if result["ASX Appendix 4C Cash AUD"] is not None:
        result["ASX Local Filing Status"] = "ISSUER ANNOUNCEMENTS AND CASH FIGURE EXTRACTED — MANUAL REVIEW REQUIRED"
    elif result["ASX PDF Text Extractions Successful"]:
        result["ASX Local Filing Status"] = "ISSUER ANNOUNCEMENTS FOUND; PDF TEXT READ; CASH LABELS NOT RELIABLY PARSED"
        result["ASX Appendix 4C Evidence Status"] = "PDF TEXT READ — NO RELIABLE CASH EXTRACTION"
    else:
        result["ASX Local Filing Status"] = "ISSUER ANNOUNCEMENTS FOUND; PDF DOWNLOAD/TEXT EXTRACTION INCOMPLETE"
    return result

def analyze_company(symbol, discovered_name, cik_map):
    discovery_source = DISCOVERY_META.get(symbol, "")
    listing_market = _market_for_candidate(symbol, discovery_source)
    is_international = _is_international_symbol(symbol) or "ASX official" in discovery_source
    row = {
        "Ticker": symbol, "Company": discovered_name, "Price USD": None, "Market cap USD": None,
        "Listing Market": listing_market,
        "International Candidate": "YES" if is_international else "NO",
        "Discovery Source": discovery_source or "Unknown",
        "Financial Data Coverage": "SEC issuer data available" if cik_map.get(symbol) else "Non-SEC / international issuer — local filings required",
        "Quote Currency": "UNKNOWN",
        "Market Cap (Quote Currency)": None,
        "Price (Quote Currency)": None,
        "International Screen Status": "PRELIMINARY — local-currency and local-filing checks required" if is_international else "US/SEC screen",
    }
    risks, notes = [], []
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.get_info()
        row["Company"] = info.get("shortName") or info.get("longName") or discovered_name
        quote_currency = str(info.get("currency") or "").upper()
        row["Quote Currency"] = quote_currency or "UNKNOWN"
        row["Market Cap (Quote Currency)"] = info.get("marketCap")
        # Never label a local-currency market cap/price as USD. USD-normalization
        # is deliberately deferred until a dated FX rate is available.
        if quote_currency == "USD":
            row["Market cap USD"] = info.get("marketCap")
        else:
            row["Market cap USD"] = None
        history = ticker.history(period="5d")
        if not history.empty:
            latest_price = float(history["Close"].dropna().iloc[-1])
            row["Price (Quote Currency)"] = latest_price
            row["Price USD"] = latest_price if quote_currency == "USD" else None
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
            row.update(sec_company_filing_data(cik, max_filings=20))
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
    if listing_market == "Australia ASX":
        try:
            row.update(asx_local_filing_enrichment(symbol))
        except Exception as exc:
            row["ASX Local Filing Status"] = f"ERROR: {str(exc)[:160]}"
        row["International Screen Status"] = "ASX LOCAL FILINGS: " + str(row.get("ASX Local Filing Status", "NOT VERIFIED"))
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
    """V24: opportunity and evidence are separate; filing mentions never equal a cap-table audit."""
    _audit_instrument_evidence(row)
    def num(v):
        try: return float(v) if v not in (None, "") else None
        except (TypeError, ValueError): return None
    score, reasons = 40, []
    mc, runway = num(row.get("Market cap USD")), num(row.get("Runway months"))
    if mc is None: score -= 10; reasons.append("market cap missing -10")
    elif mc <= 500_000_000: score += 15; reasons.append("core target <=$500m +15")
    elif mc <= 1_000_000_000: score += 4; reasons.append("near-miss $500m-$1bn +4")
    elif mc <= 2_000_000_000: score -= 12; reasons.append("above target $1bn-$2bn -12")
    else: score -= 30; reasons.append("outside target >$2bn -30")
    cfo = str(row.get("Operating cash-flow status", ""))
    if cfo.startswith("POSITIVE"): score += 8; reasons.append("positive average operating cash flow +8")
    elif cfo.startswith("VARIABLE"): reasons.append("variable cash flow; runway not relied upon")
    elif runway is None: score -= 10; reasons.append("runway unknown -10")
    elif runway >= 24: score += 18; reasons.append("runway >=24m +18")
    elif runway >= 18: score += 12; reasons.append("runway >=18m +12")
    elif runway >= 12: score += 5; reasons.append("runway >=12m +5")
    elif runway < 6: score -= 22; reasons.append("runway <6m -22")
    else: score -= 14; reasons.append("runway 6-11m -14")
    phase = str(row.get("Active best phase", "")).upper().replace(" ", "")
    active = num(row.get("Active verified trials")) or 0
    if active > 0 and "PHASE3" in phase: score += 20; reasons.append("active Phase 3 lead-sponsor match +20; rights not proven")
    elif active > 0 and "PHASE2" in phase: score += 16; reasons.append("active Phase 2 lead-sponsor match +16; rights not proven")
    elif active > 0 and "PHASE1" in phase: score += 6; reasons.append("active Phase 1 lead-sponsor match +6; rights not proven")
    else: reasons.append("no active sponsor-matched phase; no clinical bonus")
    if row.get("Next registry milestone"): score += 2; reasons.append("registry completion milestone +2; not readout")
    insider_count, insider_usd = num(row.get("Insider open-market purchase count")) or 0, num(row.get("Insider open-market purchase USD")) or 0
    if insider_count > 0 and insider_usd >= 50000: score += 5; reasons.append("Form 4 P-code purchases >=$50k +5")
    elif insider_count > 0 and insider_usd > 0: score += 2; reasons.append("Form 4 P-code purchase +2")
    flags = str(row.get("Dilution evidence flags", ""))
    if flags and "No keyword hits" not in flags and "NOT VERIFIED" not in flags:
        n = min(5, max(1, len([x for x in flags.split(";") if x.strip()])))
        score -= 5*n; reasons.append(f"SEC financing keyword flags -{5*n}; manual audit required")
    else: score -= 7; reasons.append("capital structure not fully reconciled -7")
    sec_ok = str(row.get("SEC filing scan status", "")).startswith("SCANNED")
    cash_ok = row.get("Cash freshness") in ("FRESH_ENOUGH_FOR_SCREEN", "FRESH_CASH_GENERATING", "VARIABLE_CFO_RUNWAY_NOT_RELIABLE")
    has_cash_date = bool(row.get("Cash date"))
    form4_ok = str(row.get("Insider purchase status", "")).startswith(("SCANNED", "NO RECENT"))
    # Dimension-level evidence: coverage is not the same as verification.
    clinical_conf = 20 if active > 0 else 0
    finance_conf = min(100, (25 if cash_ok else 0) + (15 if has_cash_date else 0) + (20 if sec_ok else 0))
    dilution_conf = min(35, (20 if sec_ok else 0) + (15 if row.get("Unique Instrument Mention Count", 0) else 0))
    insider_conf = 60 if form4_ok else 0  # confirms sampled filing scan only
    catalyst_conf = 20 if row.get("Next registry milestone") else 0
    rights_conf = 0  # requires actual primary agreement review
    cap_table_conf = 0  # requires complete instrument-by-instrument reconciliation
    dims = [clinical_conf, finance_conf, dilution_conf, insider_conf, catalyst_conf, rights_conf, cap_table_conf]
    confidence = round(sum(dims)/len(dims))
    if active <= 0: score = min(score, 54)
    if not sec_ok: score = min(score, 59)
    # V26+ hard data-quality gate: stale/missing cash cannot be presented as a
    # finance-ready candidate, even when a historical runway can be calculated.
    if not cash_ok:
        score = min(score, 54)
        reasons.append("cash data stale/incomplete — score capped at 54 until latest filing is verified")
    share_flags = str(row.get("Share Count Quality Flags", ""))
    if any(flag in share_flags for flag in ("SCALE_CONFLICT", "IMPLAUSIBLY_HIGH", "PERIODS_NOT_COMPARABLE")):
        score = min(score, 54)
        reasons.append("share-count scale/date conflict — score capped at 54 pending primary-filing review")
    elif "STALE_OVER_550D" in share_flags:
        score = min(score, 59)
        reasons.append("share-count evidence stale — score capped at 59")
    score = max(0, min(100, int(round(score))))
    rights_verified = str(row.get("Clinical Rights Status", "")).startswith("VERIFIED")
    fd_verified = str(row.get("Fully Diluted Shares Status", "")).startswith("VERIFIED")
    if score >= 75 and confidence >= 85 and mc is not None and mc <= 500_000_000 and active > 0 and rights_verified and fd_verified:
        light, label = "GREEN", "GREEN — documented research candidate"
    elif score >= 55 and mc is not None and mc <= 1_000_000_000:
        light, label = "YELLOW", "YELLOW — investigate; evidence or risk checks incomplete"
    else:
        light, label = "RED", "RED — low priority / outside target / major evidence gaps"
    if str(row.get("International Candidate", "NO")) == "YES":
        row["International Screen Status"] = "PRELIMINARY ONLY — USD market cap, local filings, cash/runway and dilution require verification"
        reasons.append("international issuer: local-currency and local-filing validation required")
    row["V33 Opportunity Score"] = score
    row["V33 Evidence Confidence %"] = confidence
    row["V33 Evidence Confidence"] = "HIGH" if confidence >= 80 else "MEDIUM" if confidence >= 55 else "LOW"
    row["V33 Traffic Light"] = light
    row["V33 Traffic Light Label"] = label
    row["V25 Evidence Breakdown"] = row.get("V24 Evidence Breakdown", "")
    row["V33 Label"] = label
    row["V24 Opportunity Score"] = score
    row["V24 Evidence Confidence %"] = confidence
    row["V24 Evidence Confidence"] = "HIGH" if confidence >= 80 else "MEDIUM" if confidence >= 55 else "LOW"
    row["V24 Traffic Light"] = light
    row["V24 Traffic Light Label"] = label
    row["V24 Evidence Breakdown"] = f"Clinical sponsor-match {clinical_conf}% | Finance {finance_conf}% | Dilution filing coverage {dilution_conf}% | Form 4 scan coverage {insider_conf}% | Registry milestone {catalyst_conf}% | Rights {rights_conf}% | Fully diluted cap table {cap_table_conf}%"
    row["V24 Clinical Rights Status"] = "NOT VERIFIED — verify molecule, ownership/licence, territory, royalties/milestones, partner responsibilities and development obligations in executed primary agreements"
    row["V24 Fully Diluted Shares Status"] = "NOT VERIFIED — reconcile latest basic shares, outstanding warrants by tranche, pre-funded warrants, converts, options/RSUs, ATM shares sold and subsequent events"
    row["V24 ATM Capacity vs Usage Status"] = row.get("ATM Capacity vs Usage Status", "NOT VERIFIED")
    row["V24 Warrant Outstanding Status"] = row.get("Warrant Outstanding Status", "NOT VERIFIED")
    row["V24 Convertible Status"] = row.get("Convertible Status", "NOT VERIFIED")
    row["V24 Dilution Reconciliation Checklist"] = "For each tranche: issue date; original and remaining quantity; strike/conversion price; expiry/maturity; cashless terms; resets; exercises/cancellations; resale registration; shares issued after period-end; cross-check 10-Q/10-K, 8-K, prospectus and transfer-agent/basic-share disclosures"
    row["V24 Clinical Rights Checklist"] = "Exact molecule/intervention; executed licence/collaboration; territory; exclusivity; royalties; milestones; option rights; development/commercialization responsibilities; current programme status"
    row["V24 Catalyst Checklist"] = "Company IR/SEC announcement URL; announcement date; exact event; expected window; whether date is confirmed or guidance; NCT cross-check; do not treat registry primary completion as readout"
    row["V24 Score Explanation"] = "; ".join(reasons)
    row["V25 Score Explanation"] = row["V24 Score Explanation"]
    row["V24 Evidence Confidence % Clinical"] = clinical_conf
    row["V24 Evidence Confidence % Finance"] = finance_conf
    row["V24 Evidence Confidence % Dilution"] = dilution_conf
    row["V24 Evidence Confidence % Insider"] = insider_conf
    row["V24 Evidence Confidence % Catalyst"] = catalyst_conf
    row["V24 Evidence Confidence % Rights"] = rights_conf
    row["V24 Evidence Confidence % Cap Table"] = cap_table_conf
    row["V24 Universe Fit"] = "CORE TARGET <=$500M" if mc is not None and mc <= 500_000_000 else "NEAR-MISS $500M-$1B" if mc is not None and mc <= 1_000_000_000 else "OUTSIDE TARGET SIZE" if mc is not None else "MARKET CAP UNKNOWN"
    # Compatibility columns keep downstream email/CSV templates working while explicitly versioning data.
    row["V24 Label"] = label
    row["V23 Opportunity Score"] = score
    row["V23 Evidence Confidence %"] = confidence
    row["V23 Evidence Confidence"] = row["V24 Evidence Confidence"]
    row["V23 Traffic Light"] = light
    row["V23 Traffic Light Label"] = label
    row["V24 Label"] = label
    row["V23 Label"] = label
    row["V23 Score Explanation"] = row["V24 Score Explanation"]
    row["V23 Evidence Breakdown"] = row["V24 Evidence Breakdown"]
    _audit_instrument_evidence(row)
    return score


def send_report(rows, warnings, timestamp, new_tickers=None, baseline=False):
    new_tickers = new_tickers or []
    sender = os.environ["GMAIL_SENDER"]
    app_password = os.environ["GMAIL_APP_PASSWORD"]
    recipient = os.getenv("REPORT_TO", "superlauge99@gmail.com")
    for row in rows:
        score_company(row)
    rows.sort(key=lambda r: (-(r.get("V24 Opportunity Score") or 0), -(r.get("V24 Evidence Confidence %") or 0), r.get("Ticker", "")))
    watch = {r.get("Ticker"): r for r in rows if r.get("Ticker") in ("ICU", "CRVO")}
    candidates = [r for r in rows if r.get("Ticker") not in ("ICU", "CRVO")]
    core = [r for r in candidates if r.get("V24 Universe Fit") == "CORE TARGET <=$500M"]
    top = core[:5]
    near_miss = [r for r in candidates if r.get("V24 Universe Fit") == "NEAR-MISS $500M-$1B"][:5]
    fields = list(dict.fromkeys(k for row in rows for k in row.keys()))
    csv_buffer = io.StringIO()
    writer = csv.DictWriter(csv_buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader(); writer.writerows(rows)
    csv_path = os.getenv("REPORT_CSV_PATH", "biotech_daily_scan_v33.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as csv_file:
        csv_file.write(csv_buffer.getvalue())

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
            f"<tr><td><b>#{i} {esc(r.get('Ticker'))} — {esc(r.get('Company'))}</b><br><span class='muted'>{esc(r.get('V24 Label'))}</span></td>"
            f"<td><b>{esc(r.get('V33 Opportunity Score', r.get('V24 Opportunity Score')))}/100</b><br>{esc(r.get('V33 Evidence Confidence', r.get('V24 Evidence Confidence')))}<br>{esc(r.get('V33 Evidence Confidence %', r.get('V24 Evidence Confidence %')))}% evidens</td>"
            f"<td>{esc(phase_text(r))}<br><span class='muted'>{esc(r.get('Active verified trials', 0))} lead-sponsor trial(s)</span></td>"
            f"<td>{money(r.get('Market cap USD'))}<br>Runway: {esc(runway_txt)}</td></tr>"
            f"<tr><td colspan='4' class='detail'><b>Registry:</b> {esc(r.get('Trial evidence'))}<br><b>Næste registrerede milepæl:</b> {esc(r.get('Next registry milestone'))}"
            f"<br><b>SEC-finansieringsflag:</b> {esc(r.get('Dilution evidence flags'))}<br><b>SEC filing scan:</b> {esc(r.get('SEC filing scan status'))}"
            f"<br><b>Likvide midler:</b> {money(r.get('SEC liquid resources USD'))}; {esc(r.get('Cash composition'))}; dato {esc(r.get('Cash date'))}; cash age {esc(r.get('Cash age days'))} dage; burn-data age {esc(r.get('Burn data age days'))} dage"
            f"<br><b>Cash-flow:</b> {esc(r.get('Operating cash-flow status'))}"
            f"<br><b>Insider Form 4:</b> {esc(r.get('Insider purchase status'))}; {esc(r.get('Insider open-market purchase count'))} open-market purchases; approx. {money(r.get('Insider open-market purchase USD'))}<br><b>Insider evidence:</b> {esc(r.get('Insider purchase evidence'))}"
            f"<br><b>Katalysatorforbehold:</b> {esc(r.get('V24 Catalyst Quality'))}<br><b>Rettigheder:</b> {esc(r.get('V24 Clinical Rights Status'))}<br><b>Udvanding:</b> {esc(r.get('V24 Fully Diluted Shares Status'))}<br><b>Warrant:</b> {esc(r.get('Warrant Evidence'))}<br><b>ATM:</b> {esc(r.get('ATM Evidence'))}<br><b>Konvertible:</b> {esc(r.get('Convertible Evidence'))}<br><b>Instrumentuddrag:</b> {esc(r.get('Instrument Evidence Detail'))}<br><b>SEC-mentions:</b> {esc(r.get('Instrument Mention Count Raw'))} rå / {esc(r.get('Unique Instrument Mention Count'))} unikke tekstfund; <b>gentagne fund fjernet:</b> {esc(r.get('Repeated Disclosure Mentions Removed'))}<br><b>V29 dilution lead counts:</b> warrants {esc(r.get('Warrant Mention Leads'))}, ATM {esc(r.get('ATM Mention Leads'))}, converts {esc(r.get('Convertible Mention Leads'))}, options/RSUs {esc(r.get('Option RSU Mention Leads'))}, offering shares {esc(r.get('Offering Share Mention Leads'))}. {esc(r.get('Potential Dilution Calculation'))}<br><b>Warrant leads:</b> {esc(r.get('Warrant Lead Count'))}; <b>ATM-capacity leads:</b> {esc(r.get('ATM Capacity Leads'))}; <b>Convertible leads:</b> {esc(r.get('Convertible Principal Leads'))}<br><b>Basic shares (SEC XBRL):</b> {esc(r.get('Latest Basic Shares Outstanding'))} · {esc(r.get('Basic Shares Report Date'))}<br><b>Aktietal-kvalitet:</b> {esc(r.get('Share Count Quality Flags'))}<br><b>Aktietal status:</b> {esc(r.get('Fully Diluted Shares Status V29'))}<br><b>Udvandingsaudit:</b> {esc(r.get('Dilution Audit Status'))}<br><b>Evidensfordeling:</b> {esc(r.get('V24 Evidence Breakdown'))}"
            f"<br><b>Risici:</b> {esc(r.get('Risk flags'))}<br><b>Score:</b> {esc(r.get('V24 Score Explanation'))}</td></tr>"
        )
    top_rows = "".join(candidate_html(i, r) for i, r in enumerate(top, 1))
    watch_rows = []
    for ticker in ("ICU", "CRVO"):
        r = watch.get(ticker)
        if r:
            watch_rows.append(f"<tr><td><b>{ticker} — {esc(r.get('Company'))}</b></td><td>{esc(r.get('V33 Opportunity Score', r.get('V24 Opportunity Score')))}/100</td><td>{esc(r.get('V24 Evidence Confidence'))}</td><td>{esc(r.get('Risk flags'))}<br><b>Finansiering:</b> {esc(r.get('Dilution evidence flags'))}</td></tr>")
        else:
            watch_rows.append(f"<tr><td><b>{ticker}</b></td><td colspan='3'>Ikke returneret i denne scanning — kræver særskilt kontrol</td></tr>")
    fresh = sum(1 for r in rows if r.get("Cash freshness") in ("FRESH_ENOUGH_FOR_SCREEN", "FRESH_CASH_GENERATING", "VARIABLE_CFO_RUNWAY_NOT_RELIABLE"))
    runway_known = sum(1 for r in rows if r.get("Runway months") is not None)
    phase_verified = sum(1 for r in rows if int(r.get("Active verified trials", 0) or 0) > 0)
    filing_scanned = sum(1 for r in rows if str(r.get("SEC filing scan status", "")).startswith("SCANNED"))
    warning_html = "".join(f"<li>{esc(w)}</li>" for w in warnings[:15]) or "<li>Ingen discovery-advarsler rapporteret</li>"
    body = f"""<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'><style>
    body{{margin:0;background:#f1f5f9;font-family:Arial,sans-serif;color:#172033}}.wrap{{max-width:980px;margin:auto;padding:16px}}.hero{{background:#10243a;color:white;padding:24px;border-radius:12px 12px 0 0}}.panel{{background:white;padding:20px;border:1px solid #e2e8f0}}.muted{{color:#64748b;font-size:12px}}.stats{{display:flex;flex-wrap:wrap;gap:10px}}.stat{{background:#f8fafc;padding:12px;border-radius:8px;min-width:120px}}.warning{{background:#fffbeb;border-left:4px solid #d97706;padding:14px;margin:18px 0}}table{{width:100%;border-collapse:collapse;font-size:13px}}th{{background:#f1f5f9;text-align:left}}td,th{{padding:10px;border-bottom:1px solid #e2e8f0;vertical-align:top}}.detail{{background:#fafafa;color:#334155;padding:8px 12px 14px;line-height:1.55}}
    </style></head><body><div class='wrap'><div class='hero'><div style='letter-spacing:2px;color:#a8c7df;font-size:12px'>BIOTECH DAILY INTELLIGENCE</div><h1>V33.1 — ASX issuer evidence + PDF diagnostics + dilution review</h1><div>{esc(timestamp)} · Europe/Copenhagen</div></div><div class='panel'>
    <div class='stats'><div class='stat'><b style='font-size:24px'>{len(rows)}</b><br>Analyserede selskaber</div><div class='stat'><b style='font-size:24px'>{len(top)}</b><br>Research-prioriteter</div><div class='stat'><b style='font-size:24px'>{phase_verified}</b><br>Lead-sponsor-match på trials</div><div class='stat'><b style='font-size:24px'>{fresh}</b><br>Friske cash/burn-data</div><div class='stat'><b style='font-size:24px'>{runway_known}</b><br>Runway-estimater</div><div class='stat'><b style='font-size:24px'>{filing_scanned}</b><br>SEC filing-tekster scannet</div></div>
    <div class='warning'><b>Sådan skal rapporten læses:</b> Discovery kombinerer officielle Nasdaq Trader-lister for Nasdaq/NYSE/NYSE American/andre US-markeder, Nasdaq-screener og Yahoo Finance-søgninger, som kan finde enkelte internationale listings. Det er bred US-listed discovery med international supplement — ikke en komplet liste over alle verdens børser. Opportunity Score er en research-prioritet — ikke sandsynlighed for klinisk succes eller kursstigning. Evidence Confidence er separat. Core-listen begrænses til markedsværdi <= $500M; selskaber udenfor vises separat. ClinicalTrials.gov lead-sponsor-match bekræfter ikke alene, at selskabet ejer/interesserer sig for interventionen. Primær completion date er en forsøgsregisterdato, ikke en garanteret readout. SEC-keyword-scan er en risikoscreening, ikke en fuld opgørelse af warrants, ATM, konvertible værdipapirer eller fuldt udvandet aktieantal. Form 4-screeningen tæller kun transaktionskode P i udvalgte filings; den er ikke komplet insider-ejerskabsanalyse. Ingen keyword hits betyder ikke, at udvanding ikke findes.</div>
    <div class='warning'><b>Nye selskaber siden sidste scanning:</b> {esc(', '.join(new_tickers) if new_tickers else ('Første historik oprettet — nye fund vises fra næste scanning' if baseline else 'Ingen nye tickers i denne scanning'))}</div><p><b>Trafiklys:</b> 🟢 GREEN = høj prioritet (stadig research) · 🟡 YELLOW = undersøg nærmere · 🔴 RED = lav prioritet eller væsentlige datamangler.</p><h2>DAGENS BEDSTE MULIGHEDER — top 5 først; fuld core-liste i CSV (markedsværdi <= $500M)</h2><p class='muted'>Sorteret efter score og evidensdækning. Kandidater med utilstrækkelig dokumentation får scoreloft og lavere evidensstatus.</p><table><tr><th>Selskab</th><th>Score / evidens</th><th>Klinik</th><th>Størrelse / runway</th></tr>{top_rows}</table>
    <h2>Sekundær shortlist ($500M-$1B)</h2><p>{", ".join(esc(r.get("Ticker")) for r in near_miss) or "Ingen kvalificerede nærkandidater"}</p><h2>Særskilt watchlist — altid med</h2><table><tr><th>Ticker</th><th>Score</th><th>Evidens</th><th>Flag</th></tr>{''.join(watch_rows)}</table>
    <h2>Datadækning</h2><ul><li>Cash freshness: {fresh}/{len(rows)} selskaber med cash og burn-data inden for 180 dage. V26 scorer højst 54 ved forældede/manglende cash-data.</li><li>Runway: {runway_known}/{len(rows)} selskaber med beregneligt estimat.</li><li>ClinicalTrials.gov lead-sponsor-match: {phase_verified}/{len(rows)} selskaber.</li><li>SEC filing-tekster scannet: {filing_scanned}/{len(rows)} selskaber. Kun udvalgte nyere relevante filings.</li><li>Form 4: open-market P-code transaktioner screenet særskilt; grants, optioner og øvrige ejerændringer er ikke insiderkøb.</li><li>V24 udtrækker strukturerede instrument-leads (warrantantal, ATM-beløb, konvertibel hovedstol og udbudte aktier) fra tekstuddrag. Det er fortsat ikke en fuld afstemning; beløb kan overlappe på tværs af filings.</li><li>Kliniske rettigheder og selskabsbekræftede katalysatorer forbliver markeret NOT VERIFIED, indtil primærdokument og officiel meddelelse er dokumenteret.</li></ul>
    <h2>Discovery-kvalitet</h2><p>Nasdaq Trader-listede rækker: {DISCOVERY_STATS.get('nasdaq_trader_rows', 0)} · Nasdaq Trader biotech matches: {DISCOVERY_STATS.get('nasdaq_trader_matches', 0)} · Andre US-børser rækker: {DISCOVERY_STATS.get('otherlisted_rows', 0)} · Andre US-børser matches: {DISCOVERY_STATS.get('otherlisted_matches', 0)} · Nasdaq screener rows: {DISCOVERY_STATS.get('nasdaq_rows', 0)} · Nasdaq screener matches: {DISCOVERY_STATS.get('nasdaq_matches', 0)} · Unikke dynamiske selskaber før seed-listen: {DISCOVERY_STATS.get('dynamic_unique', 0)} · ASX official rows: {DISCOVERY_STATS.get('asx_rows', 0)} · ASX biotech matches: {DISCOVERY_STATS.get('asx_matches', 0)} · Yahoo successful queries: {DISCOVERY_STATS.get('yahoo_queries_ok', 0)}/{len(DISCOVERY_TERMS)} · Yahoo equity matches: {DISCOVERY_STATS.get('yahoo_matches', 0)} · International suffix matches: {DISCOVERY_STATS.get('international_suffix_matches', 0)} · International pool: {DISCOVERY_STATS.get('international_candidate_pool', 0)} (included {DISCOVERY_STATS.get('international_included', 0)}) · Market buckets: {html.escape(json.dumps(DISCOVERY_STATS.get('international_markets', {}), sort_keys=True))}</p><h2>Discovery-advarsler</h2><ul>{warning_html}</ul>
    <p class='muted' style='border-top:1px solid #e2e8f0;padding-top:14px'>Automatisk screening — ikke investeringsrådgivning. Runway er et estimat baseret på SEC XBRL cash og afledte kvartalsvise operating cash flows; det kan overse restricted cash, senere finansiering, milepælsbetalinger, ændringer i burn og regnskabsmæssige klassifikationer. Bekræft væsentlige oplysninger i selskabernes egne filings, forsøgsregistre og officielle meddelelser. Fuldt udvandet aktieantal er ikke verificeret. SEC-instrumentuddrag er kun leads. V33 also reports SEC XBRL basic and weighted-average diluted share facts where available; neither equals a fully diluted share count. Kliniske rettigheder kræver aftalegennemgang; katalysatorer kræver selskabsmeddelelse. Fuld kandidatliste, rå evidens og SEC-uddrag er vedhæftet som CSV.</p>
    </div></div></body></html>"""
    msg = EmailMessage()
    msg["Subject"] = f"Biotech Daily Intelligence V33.1 — {timestamp[:10]} — {len(rows)} selskaber"
    msg["From"], msg["To"] = sender, recipient
    msg.set_content(f"V33.1 biotech-rapport: {len(rows)} selskaber analyseret; {len(top)} core small-cap kandidater. ICU og CRVO vises separat. Instrumentmention-audit, kliniske rettighedschecklister og katalysator-checklister er med; de er ikke automatisk juridisk verificeret. Se HTML og CSV.")
    msg.add_alternative(body, subtype="html")
    msg.add_attachment(csv_buffer.getvalue().encode("utf-8-sig"), maintype="text", subtype="csv", filename="biotech_daily_scan_v33.csv")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=35) as smtp:
        smtp.login(sender, app_password)
        smtp.send_message(msg)


def main():
    now = datetime.now(TZ)
    force_scan = os.getenv("FORCE_SCAN", "0") == "1"
    event_name = os.getenv("GITHUB_EVENT_NAME", "")
    scheduled_cron = os.getenv("SCHEDULE_CRON", "").strip()

    # GitHub scheduled workflows can start late. Select the UTC trigger that
    # corresponds to 08:00 Europe/Copenhagen, but do not reject it merely
    # because GitHub started it a few minutes (or an hour) late.
    if not force_scan and event_name == "schedule":
        expected_cron = "0 6 * * *" if now.dst() else "0 7 * * *"
        if scheduled_cron != expected_cron:
            print(
                f"Skip: schedule {scheduled_cron!r} is not the 08:00 "
                f"Europe/Copenhagen trigger for today; expected {expected_cron!r}."
            )
            return
    elif not force_scan and now.hour != 8:
        print(
            f"Skip: local time is {now:%H:%M}; manual/non-scheduled run "
            "is not at the intended 08:00 send time."
        )
        return

    print(f"Starting biotech scan at {now:%Y-%m-%d %H:%M:%S %Z}.")
    candidates, warnings = discover_candidates()
    # discover_candidates already applies separate domestic and international caps.
    symbols = list(candidates.items())
    print(
        "Candidate pools: "
        f"domestic={DISCOVERY_STATS.get('domestic_candidate_pool', 0)} "
        f"(included {DISCOVERY_STATS.get('domestic_included', 0)}), "
        f"international={DISCOVERY_STATS.get('international_candidate_pool', 0)} "
        f"(included {DISCOVERY_STATS.get('international_included', 0)})."
    )
    sec_data = get_json("https://www.sec.gov/files/company_tickers.json")
    cik_map = {str(v["ticker"]).upper(): str(v["cik_str"]).zfill(10) for v in sec_data.values() if v.get("ticker") and v.get("cik_str") is not None}
    results = []
    for index, (symbol, name) in enumerate(symbols, 1):
        try:
            row = analyze_company(symbol, name, cik_map)
            row["Discovery Source"] = DISCOVERY_META.get(symbol, "Unknown")
            row["Listing Market"] = _market_for_candidate(symbol, row["Discovery Source"])
            row["International Candidate"] = "YES" if (_is_international_symbol(symbol) or "ASX official" in row["Discovery Source"]) else "NO"
            results.append(row)
        except Exception as exc:
            results.append({"Ticker": symbol, "Company": name, "Risk flags": f"Scan error: {str(exc)[:180]}", "Evidence notes": "No reliable analysis returned"})
        if index % 10 == 0:
            print(f"Analysed {index}/{len(symbols)}")
        time.sleep(0.15)
    existing = {r.get("Ticker") for r in results}
    for symbol, fallback in (("ICU", "SeaStar Medical Holding Corporation"), ("CRVO", "CervoMed Inc.")):
        if symbol not in existing:
            try:
                row = analyze_company(symbol, fallback, cik_map)
                row["Discovery Source"] = DISCOVERY_META.get(symbol, "Portfolio watchlist")
                results.append(row)
            except Exception as exc:
                results.append({"Ticker": symbol, "Company": fallback, "Risk flags": str(exc)[:180]})
    stamp = now.strftime("%Y-%m-%d %H:%M")
    dynamic_sources = DISCOVERY_STATS.get("dynamic_unique", 0)
    for row in results:
        row["Discovery Dynamic Match Count"] = dynamic_sources
        row["Discovery Nasdaq Matches"] = DISCOVERY_STATS.get("nasdaq_matches", 0)
        row["Discovery Nasdaq Trader Matches"] = DISCOVERY_STATS.get("nasdaq_trader_matches", 0)
        row["Discovery Other US Exchange Matches"] = DISCOVERY_STATS.get("otherlisted_matches", 0)
        row["Discovery Yahoo Matches"] = DISCOVERY_STATS.get("yahoo_matches", 0)
        row["Discovery Yahoo Queries Successful"] = DISCOVERY_STATS.get("yahoo_queries_ok", 0)
        row["Discovery International Suffix Matches"] = DISCOVERY_STATS.get("international_suffix_matches", 0)
        row["Discovery Seed Count"] = DISCOVERY_STATS.get("seed_count", 0)
        row["Discovery ASX Rows"] = DISCOVERY_STATS.get("asx_rows", 0)
        row["Discovery ASX Matches"] = DISCOVERY_STATS.get("asx_matches", 0)
        row["Discovery International Markets"] = json.dumps(DISCOVERY_STATS.get("international_markets", {}), sort_keys=True)
        row["Discovery International Source Matches"] = DISCOVERY_STATS.get("international_source_matches", 0)
        row["Discovery Health"] = "DYNAMIC DISCOVERY RETURNED MATCHES" if dynamic_sources else "SEED-LIST ONLY — DISCOVERY DEGRADED"
    new_tickers, baseline = save_scan_history(results, stamp)
    print(
        "Discovery diagnostics: "
        f"Nasdaq Trader rows={DISCOVERY_STATS.get('nasdaq_trader_rows', 0)}, matches={DISCOVERY_STATS.get('nasdaq_trader_matches', 0)}; "
        f"other US exchange rows={DISCOVERY_STATS.get('otherlisted_rows', 0)}, matches={DISCOVERY_STATS.get('otherlisted_matches', 0)}; "
        f"Nasdaq screener rows={DISCOVERY_STATS.get('nasdaq_rows', 0)}, matches={DISCOVERY_STATS.get('nasdaq_matches', 0)}; "
        f"ASX rows={DISCOVERY_STATS.get('asx_rows', 0)}, matches={DISCOVERY_STATS.get('asx_matches', 0)}; "
        f"Yahoo successful queries={DISCOVERY_STATS.get('yahoo_queries_ok', 0)}/{len(DISCOVERY_TERMS)}, "
        f"Yahoo quotes={DISCOVERY_STATS.get('yahoo_quotes', 0)}, matches={DISCOVERY_STATS.get('yahoo_matches', 0)}, "
        f"international suffix matches={DISCOVERY_STATS.get('international_suffix_matches', 0)}, "
        f"markets={json.dumps(DISCOVERY_STATS.get('international_markets', {}), sort_keys=True)}, "
        f"international pool={DISCOVERY_STATS.get('international_candidate_pool', 0)} "
        f"included={DISCOVERY_STATS.get('international_included', 0)}"
    )
    print(f"Discovery universe: {len(candidates)} tickers; new since previous scan: {len(new_tickers)}" + (" (history baseline created)" if baseline else ""))
    send_report(results, warnings, stamp, new_tickers=new_tickers, baseline=baseline)
    print(f"V33.1 report sent to {os.getenv('REPORT_TO', 'superlauge99@gmail.com')}")


if __name__ == "__main__":
    main()
