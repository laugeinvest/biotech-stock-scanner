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

def financials_from_facts(facts):
    cash=latest_fact(facts,["CashAndCashEquivalentsAtCarryingValue","CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],True)
    q=[]
    for taxonomy in facts.get("facts",{}).values():
        for tag in ("NetCashProvidedByUsedInOperatingActivities","NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"):
            for unit, unit_rows in taxonomy.get(tag,{}).get("units",{}).items():
                if unit != "USD": continue
                q.extend(x for x in unit_rows if x.get("start") and x.get("end") and
                         70 <= (datetime.fromisoformat(x["end"])-datetime.fromisoformat(x["start"])).days <= 110)
    by_end={}
    for item in sorted(q,key=lambda x:(x.get("filed",""),x.get("accn",""))): by_end[item["end"]]=item
    periods=sorted(by_end.values(),key=lambda x:x["end"])[-4:]
    flows=[float(x["val"]) for x in periods]
    avg_flow=sum(flows)/len(flows) if flows else None
    burn=max(0.0,-avg_flow) if avg_flow is not None else None
    cash_value=float(cash["val"]) if cash else None
    cash_date=cash.get("end") if cash else None
    cash_age=(datetime.now(TZ).date()-datetime.fromisoformat(cash_date).date()).days if cash_date else None
    burn_date=max((x["end"] for x in periods),default=None)
    burn_age=(datetime.now(TZ).date()-datetime.fromisoformat(burn_date).date()).days if burn_date else None
    cash_fresh=cash_age is not None and 0<=cash_age<=180
    burn_fresh=burn_age is not None and 0<=burn_age<=180
    runway=cash_value/burn*3 if cash_value and cash_value>0 and burn and burn>0 and cash_fresh and burn_fresh else None
    freshness="Current enough for screening" if cash_fresh and burn_fresh else "STALE / incomplete — runway suppressed"
    return cash_value,cash_date,cash.get("filed") if cash else None,cash_age,freshness,burn_date,burn_age,runway

def analyze_company(symbol, discovered_name, cik_map):
    row = {
        "Ticker": symbol, "Company": discovered_name, "Price USD": None, "Market cap USD": None,
        "SEC cash USD": None, "Cash date": None, "Runway months": None,
        "Active trial leads": 0, "Risk flags": "", "Evidence notes": "",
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
            (cash_value,cash_date,cash_filed,cash_age,cash_freshness,
             burn_date,burn_age,runway)=financials_from_facts(facts)
            row["SEC cash USD"]=cash_value
            row["Cash date"]=cash_date
            row["Cash filed date"]=cash_filed
            row["Cash age days"]=cash_age
            row["Cash freshness"]=cash_freshness
            row["Latest burn quarter end"]=burn_date
            row["Burn data age days"]=burn_age
            row["Runway months"]=runway
            if runway is None:
                risks.append("Runway unavailable or suppressed because source data is stale/incomplete")
            if cash_age is not None and cash_age>180:
                risks.append(f"STALE SEC cash figure: {cash_age} days old")
            if burn_age is not None and burn_age>180:
                risks.append(f"STALE operating cash-flow data: {burn_age} days old")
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
    if runway is None:
        risks.append("Runway unavailable")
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

def score_company(row):
    """Preliminary V14 triage score; not a probability of clinical success."""
    score=50; reasons=[]; runway=row.get("Runway months")
    if runway is None: score-=8; reasons.append("runway unverified -8")
    elif runway>=24: score+=20; reasons.append("runway >=24m +20")
    elif runway>=18: score+=16; reasons.append("runway >=18m +16")
    elif runway>=12: score+=10; reasons.append("runway >=12m +10")
    elif runway<6: score-=18; reasons.append("runway <6m -18")
    else: score-=8; reasons.append("runway 6-11m -8")
    if row.get("Cash freshness")=="Current enough for screening": score+=8; reasons.append("fresh SEC cash +8")
    else: score-=8; reasons.append("cash data stale/incomplete -8")
    risks=row.get("Risk flags","").lower()
    if any(k in risks for k in ("warrant","convertible","equity-line","atm","at-the-market")):
        score-=15; reasons.append("financing/dilution keyword flag -15")
    if "registration/prospectus" in risks or "prospectus filing" in risks:
        score-=5; reasons.append("recent registration/prospectus -5")
    if row.get("Active trial leads",0): score+=4; reasons.append("active trial name-search lead +4; sponsor unverified")
    else: score-=3; reasons.append("no active trial name-search lead -3")
    if row.get("SEC cash USD") is not None: score+=5; reasons.append("SEC cash value available +5")
    score=max(1,min(100,int(round(score))))
    label="GREEN — PRIORITY REVIEW" if score>=75 else ("YELLOW — WATCH / VERIFY" if score>=55 else "RED — HIGH RISK / LOW EVIDENCE")
    return score,label,"; ".join(reasons)

def send_report(rows, warnings, timestamp):
    sender = os.environ["GMAIL_SENDER"]
    app_password = os.environ["GMAIL_APP_PASSWORD"]
    recipient = os.getenv("REPORT_TO", "superlauge99@gmail.com")
    for row in rows:
        score,label,reason=score_company(row)
        row["Preliminary screen score"]=score
        row["Screen label"]=label
        row["Score explanation"]=reason
    rows.sort(key=lambda r:(-(r.get("Preliminary screen score") or 0),r.get("Ticker","")))
    fields = list(rows[0].keys()) if rows else ["Ticker", "Company"]
    csv_buffer = io.StringIO()
    writer = csv.DictWriter(csv_buffer, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    columns = ["Ticker","Company","Preliminary screen score","Screen label","Price USD","Market cap USD","SEC cash USD","Cash date","Cash age days","Runway months","Active trial leads","Risk flags"]
    table = "".join("<tr>" + "".join(
        f"<td>{html.escape(str(item.get(col) if item.get(col) is not None else 'N/A'))}</td>"
        for col in columns) + "</tr>" for item in rows[:30])
    warning_html = "".join(f"<li>{html.escape(warning)}</li>" for warning in warnings[:25]) or "<li>None reported</li>"
    body = f"""<html><body><h2>🧬 Daily Biotech Scanner V14 — Institutional Edition</h2>
<p>{html.escape(timestamp)} — Europe/Copenhagen. Analysed {len(rows)} companies.</p>
<p><b>Important:</b> This is automated screening, not investment advice. The preliminary score is a triage aid, not a probability of success. SEC cash/runway use historical reported facts and a simplified net cash-flow estimate. Trial matches are company-name search leads, not proof of sponsorship. This report does not establish a clean fully diluted share count or absence of warrants/ATM. Verify primary filings and clinical data.</p>
<table border="1" cellpadding="4"><tr>{''.join('<th>'+html.escape(c)+'</th>' for c in columns)}</tr>{table}</table>
<h3>Discovery warnings</h3><ul>{warning_html}</ul></body></html>"""
    message = EmailMessage()
    message["Subject"] = f"Daily biotech scan — {timestamp[:10]} — {len(rows)} companies"
    message["From"], message["To"] = sender, recipient
    message.set_content(f"Daily biotech scan V14 {timestamp}; analysed {len(rows)} companies. Preliminary score and CSV attached.")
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
    if now.hour != 8 and os.getenv("FORCE_SCAN", "0") != "1":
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
    print(f"Report sent to {os.getenv('REPORT_TO', 'superlauge99@gmail.com')}")

if __name__ == "__main__":
    main()
