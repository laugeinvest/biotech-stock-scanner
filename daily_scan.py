"""Headless daily email scanner. Shares the discovery/data-source approach of app.py.
Important: automated SEC runway and ClinicalTrials.gov matches are approximate screening leads.
"""
import os, csv, io, html, smtplib, time
from datetime import datetime
from zoneinfo import ZoneInfo
from email.message import EmailMessage

import requests
import yfinance as yf

TZ = ZoneInfo("Europe/Copenhagen")
UA = {"User-Agent": f"BiotechDailyScanner contact {os.getenv('SEC_CONTACT_EMAIL', 'scanner@example.com')}"}
NASDAQ_HEADERS = {**UA, "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}
MAX_CANDIDATES = int(os.getenv("MAX_CANDIDATES", "250"))
SEEDS = """AARD ABCL ACLX ADAG ADMA ADPT AGEN AGIO ALLO ALMS ALNY AMAM AMLX ANAB ANTX
APLS ARCT ARDX ARQT ASMB ATRA AUPH AVTX AXSM BCYC BCRX BDTX BEAM BMEA BMRN
BNTX BPMC CABA CGEM CGON CGTX CLDX CLLS CMPS CMPX CNTA CRBU CRDF CRNX CYTK DNLI
ELDN ELEV ENTA EVAX EYPT FATE FDMT FOLD GPCR IMCR IMNM IMTX INSM IOVA ITCI JANX
KALV KPTI KYMR LQDA MCRB MDGL MGNX MIRM MLTX MRNA NBIX NMRA NUVL NVAX OMER
OVID PGEN PTGX QURE RAPT RARE RCKT RLAY RNAC RVMD SMMT SNDX SNTI STOK SYRE
TGTX TNGX TNYA VKTX VRDN XENE XERS ZNTL ZYME""".split()
TERMS = [
    "clinical stage biotechnology", "small cap biotech", "biopharmaceutical clinical trial",
    "rare disease biotechnology", "oncology biotechnology", "cell therapy biotech",
    "gene therapy biotechnology", "emerging biopharma", "orphan drug developer",
    "RNA therapeutics", "European biotechnology company", "Canadian biotechnology company",
]

def get_json(url, params=None, headers=None):
    response = requests.get(url, params=params, headers=headers or UA, timeout=40)
    response.raise_for_status()
    return response.json()

def discover_candidates():
    found, warnings = {}, []
    for exchange in ("nasdaq", "nyse", "amex"):
        try:
            data = get_json(
                "https://api.nasdaq.com/api/screener/stocks",
                {"tableonly":"true", "limit":"5000", "offset":"0", "download":"true", "exchange":exchange},
                NASDAQ_HEADERS,
            )
            for item in data.get("data", {}).get("rows", []) or []:
                symbol = str(item.get("symbol") or "").strip().upper()
                desc = " ".join(str(item.get(k) or "") for k in ("name", "industry", "sector")).lower()
                if symbol and not any(c in symbol for c in ".^/ ") and any(
                    term in desc for term in ("biotech", "biopharma", "biopharmaceutical",
                    "pharmaceutical", "therapeutics", "gene therapy", "cell therapy")
                ):
                    found.setdefault(symbol, str(item.get("name") or symbol))
        except Exception as exc:
            warnings.append(f"{exchange} screener: {exc}")
    for term in TERMS:
        try:
            data = get_json("https://query1.finance.yahoo.com/v1/finance/search",
                            {"q":term, "quotesCount":35, "newsCount":0})
            for quote in data.get("quotes", []):
                symbol = str(quote.get("symbol") or "").upper()
                if quote.get("quoteType") == "EQUITY" and symbol and not any(c in symbol for c in "^/"):
                    found.setdefault(symbol, quote.get("shortname") or quote.get("longname") or symbol)
        except Exception as exc:
            warnings.append(f"Yahoo search '{term}': {exc}")
        time.sleep(0.15)
    for symbol in SEEDS:
        found.setdefault(symbol, symbol)
    return found, warnings

def latest_fact(facts, tag_names, instant=False):
    for tag in tag_names:
        rows = []
        for taxonomy in facts.get("facts", {}).values():
            for unit_rows in taxonomy.get(tag, {}).get("units", {}).values():
                rows.extend(x for x in unit_rows if x.get("end") and x.get("val") is not None
                            and (not instant or not x.get("start")))
        if rows:
            return sorted(rows, key=lambda x:(x.get("end",""), x.get("filed","")))[-1]
    return None

def analyze_company(symbol, discovered_name, cik_map):
    row = {
        "Ticker": symbol, "Company": discovered_name, "Price USD": None, "Market cap USD": None,
        "SEC cash USD": None, "Cash date": None, "Cash filed date": None,
        "Cash age days": None, "Cash freshness": "Unknown",
        "Latest burn quarter end": None, "Burn data age days": None,
        "Runway months": None, "Active trial leads": 0,
        "Risk flags": "", "Evidence notes": "",
    }
    risks, notes = [], []
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.get_info()
        row["Company"] = info.get("shortName") or info.get("longName") or discovered_name
        row["Market cap USD"] = info.get("marketCap")
        history = ticker.history(period="5d")
        if not history.empty:
            row["Price USD"] = float(history["Close"].dropna().iloc[-1])
    except Exception:
        risks.append("Market data unavailable")
    cik = cik_map.get(symbol)
    if cik:
        try:
            facts = get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
            cash = latest_fact(facts, ["CashAndCashEquivalentsAtCarryingValue",
                                       "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"], True)
            if cash:
                row["SEC cash USD"] = float(cash["val"])
                row["Cash date"] = cash.get("end")
                row["Cash filed date"] = cash.get("filed")
                cash_age = (datetime.now(TZ).date() -
                            datetime.fromisoformat(cash["end"]).date()).days
                row["Cash age days"] = cash_age
                cash_fresh = 0 <= cash_age <= 180
                row["Cash freshness"] = (
                    "Current enough for screening" if cash_fresh
                    else "STALE — runway suppressed"
                )
            burn_rows = []
            for taxonomy in facts.get("facts", {}).values():
                for tag in ("NetCashProvidedByUsedInOperatingActivities",
                            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"):
                    for unit_rows in taxonomy.get(tag, {}).get("units", {}).values():
                        burn_rows.extend(x for x in unit_rows if x.get("start") and x.get("end")
                            and 70 <= (datetime.fromisoformat(x["end"]) -
                                       datetime.fromisoformat(x["start"])).days <= 110)
            by_end = {}
            for item in sorted(burn_rows, key=lambda x:x.get("filed","")):
                by_end[item["end"]] = item
            latest_burn_period = sorted(by_end.values(), key=lambda x:x["end"])[-4:]
            burns = [-float(x["val"]) for x in latest_burn_period if float(x["val"]) < 0]
            if latest_burn_period:
                row["Latest burn quarter end"] = max(x["end"] for x in latest_burn_period)
            burn_age = (
                (datetime.now(TZ).date() -
                 datetime.fromisoformat(row["Latest burn quarter end"]).date()).days
                if row["Latest burn quarter end"] else None
            )
            row["Burn data age days"] = burn_age
            cash_is_fresh = row["Cash age days"] is not None and 0 <= row["Cash age days"] <= 180
            burn_is_fresh = burn_age is not None and 0 <= burn_age <= 180
            if row["SEC cash USD"] is not None and burns and cash_is_fresh and burn_is_fresh:
                average_burn = sum(burns) / len(burns)
                if average_burn > 0:
                    row["Runway months"] = row["SEC cash USD"] / average_burn * 3
            elif row["SEC cash USD"] is not None and not cash_is_fresh:
                risks.append("STALE SEC cash figure — runway suppressed")
            elif row["SEC cash USD"] is not None and not burn_is_fresh:
                risks.append("STALE operating cash-flow data — runway suppressed")
        except Exception:
            risks.append("SEC facts extraction failed")
    else:
        risks.append("No SEC CIK match")
    try:
        studies = get_json("https://clinicaltrials.gov/api/v2/studies",
            {"query.term": f'"{row["Company"]}"', "pageSize":30, "format":"json",
             "sort":"LastUpdatePostDate:desc"}).get("studies", [])
        for study in studies:
            status = study.get("protocolSection", {}).get("statusModule", {}).get("overallStatus", "")
            if status in ("RECRUITING", "ACTIVE_NOT_RECRUITING", "NOT_YET_RECRUITING", "ENROLLING_BY_INVITATION"):
                row["Active trial leads"] += 1
        if row["Active trial leads"]:
            notes.append(f'{row["Active trial leads"]} active trial name-search lead(s); verify sponsor and product')
        else:
            risks.append("No active trial lead found by company-name search")
    except Exception:
        risks.append("ClinicalTrials.gov search failed")
    runway = row["Runway months"]
    if row["SEC cash USD"] is None:
        risks.append("SEC cash unavailable")
    if row["Cash age days"] is not None and row["Cash age days"] > 180:
        risks.append(f"STALE SEC cash: {row['Cash age days']} days old")
    if row["Burn data age days"] is not None and row["Burn data age days"] > 180:
        risks.append(f"STALE operating cash-flow data: {row['Burn data age days']} days old")
    if runway is None:
        risks.append("Runway unavailable or suppressed because source data is stale/incomplete")
    elif runway < 3:
        risks.append(f"Critical estimated runway: {runway:.1f} months")
    elif runway < 6:
        risks.append(f"Short estimated runway: {runway:.1f} months")
    elif runway < 12:
        risks.append(f"Runway below 12 months: {runway:.1f} months")
    if cik:
        try:
            submissions = get_json(f"https://data.sec.gov/submissions/CIK{cik}.json")
            forms = submissions.get("filings", {}).get("recent", {}).get("form", [])[:12]
            if any(form in ("S-1", "S-3", "424B3", "424B5") for form in forms):
                risks.append("Recent registration/prospectus filing — inspect financing and resale terms")
        except Exception:
            risks.append("SEC filing inventory unavailable")
    row["Risk flags"] = "; ".join(dict.fromkeys(risks)) or "No automatic red flags; manual diligence required"
    row["Evidence notes"] = "; ".join(notes) or "No strong positive evidence automatically verified"
    return row

def send_report(rows, warnings, timestamp):
    sender = os.environ["GMAIL_SENDER"]
    app_password = os.environ["GMAIL_APP_PASSWORD"]
    recipient = os.getenv("REPORT_TO", "superlauge99@gmail.com")
    rows.sort(key=lambda r:(r.get("Runway months") is None,
                            -(r.get("Runway months") or 0),
                            -(r.get("Active trial leads") or 0)))
    fields = list(rows[0].keys()) if rows else ["Ticker", "Company"]
    csv_buffer = io.StringIO()
    writer = csv.DictWriter(csv_buffer, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    columns = ["Ticker","Company","Price USD","Market cap USD","SEC cash USD",
               "Cash date","Cash filed date","Cash age days","Cash freshness",
               "Latest burn quarter end","Burn data age days","Runway months",
               "Active trial leads","Risk flags"]
    table = "".join("<tr>" + "".join(
        f"<td>{html.escape(str(item.get(col) if item.get(col) is not None else 'N/A'))}</td>"
        for col in columns) + "</tr>" for item in rows[:30])
    warning_html = "".join(f"<li>{html.escape(warning)}</li>" for warning in warnings[:25]) or "<li>None reported</li>"
    body = f"""<html><body><h2>Daily Biotech Scanner</h2>
<p>{html.escape(timestamp)} — Europe/Copenhagen. Analysed {len(rows)} companies.</p>
<p><b>Important:</b> Automated screening, not investment advice. Runway is shown only when SEC cash and operating cash-flow periods are no more than 180 days old. Older/incomplete source data is marked stale and runway is suppressed. This does not automatically include financing after the latest balance-sheet date; check subsequent SEC filings, warrants and ATM activity. Trial matches are company-name search leads, not proof of sponsorship.</p>
<table border="1" cellpadding="4"><tr>{''.join('<th>'+html.escape(c)+'</th>' for c in columns)}</tr>{table}</table>
<h3>Discovery warnings</h3><ul>{warning_html}</ul></body></html>"""
    message = EmailMessage()
    message["Subject"] = f"Daily biotech scan — {timestamp[:10]} — {len(rows)} companies"
    message["From"], message["To"] = sender, recipient
    message.set_content(f"Daily biotech scan {timestamp}; analysed {len(rows)} companies. HTML and CSV attached.")
    message.add_alternative(body, subtype="html")
    message.add_attachment(csv_buffer.getvalue().encode("utf-8-sig"), maintype="text",
                           subtype="csv", filename="biotech_daily_scan.csv")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(sender, app_password)
        smtp.send_message(message)

def main():
    now = datetime.now(TZ)
    # Workflow runs at 06:00 and 07:00 UTC; this sends once at 08:00 local time
    # in both Danish summer and winter time. Scheduled runs can be delayed by GitHub.
    if now.hour != 8:
        print(f"Skip: local time is {now:%H:%M}; intended send time is 08:00.")
        return
    candidates, warnings = discover_candidates()
    symbols = list(candidates.items())[:MAX_CANDIDATES]
    sec_data = get_json("https://www.sec.gov/files/company_tickers.json")
    cik_map = {str(v["ticker"]).upper():str(v["cik_str"]).zfill(10)
               for v in sec_data.values() if v.get("ticker") and v.get("cik_str") is not None}
    results = []
    for index, (symbol, name) in enumerate(symbols, 1):
        try:
            results.append(analyze_company(symbol, name, cik_map))
        except Exception as exc:
            results.append({"Ticker":symbol, "Company":name, "Risk flags":f"Scan error: {exc}",
                            "Evidence notes":"No reliable analysis returned"})
        if index % 10 == 0:
            print(f"Analysed {index}/{len(symbols)}")
        time.sleep(0.12)
    existing = {item["Ticker"] for item in results}
    for symbol in ("ICU", "CRVO"):
        if symbol not in existing:
            try:
                results.append(analyze_company(symbol, symbol, cik_map))
            except Exception as exc:
                results.append({"Ticker":symbol, "Company":symbol, "Risk flags":str(exc)})
    stamp = now.strftime("%Y-%m-%d %H:%M")
    send_report(results, warnings, stamp)
    stale = sum(1 for item in results if item.get("Cash freshness", "").startswith("STALE"))
    runway_count = sum(1 for item in results if item.get("Runway months") is not None)
    print(f"Analysed companies: {len(results)}")
    print(f"Companies with a freshness-qualified runway estimate: {runway_count}")
    print(f"Companies with stale SEC cash data: {stale}")
    print(f"Report sent to {os.getenv('REPORT_TO', 'superlauge99@gmail.com')}")

if __name__ == "__main__":
    main()
