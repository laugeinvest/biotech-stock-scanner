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
    """Conservative V15 research-priority score, not a probability of success.

    Phase/sponsor, catalyst timing, warrants, ATM, converts and fully diluted shares
    are not verified by the current automated data feed. Scores are therefore capped.
    """
    score = 50
    reasons = []
    runway = row.get("Runway months")
    if runway is None:
        score -= 7; reasons.append("runway unverified -7")
    elif runway >= 24:
        score += 15; reasons.append("estimated runway >=24m +15")
    elif runway >= 18:
        score += 11; reasons.append("estimated runway >=18m +11")
    elif runway >= 12:
        score += 6; reasons.append("estimated runway >=12m +6")
    elif runway < 6:
        score -= 18; reasons.append("estimated runway <6m -18")
    else:
        score -= 9; reasons.append("estimated runway 6-11m -9")
    if row.get("Cash freshness") == "Current enough for screening":
        score += 7; reasons.append("fresh SEC cash/burn dates +7")
    else:
        score -= 6; reasons.append("cash/burn freshness incomplete -6")
    risks = str(row.get("Risk flags", "")).lower()
    if any(k in risks for k in ("warrant", "convertible", "equity-line", "atm", "at-the-market")):
        score -= 12; reasons.append("possible financing/dilution filing flag -12")
    if "registration/prospectus" in risks or "prospectus filing" in risks:
        score -= 5; reasons.append("recent registration/prospectus needs review -5")
    if row.get("Active trial leads", 0):
        score += 3; reasons.append("ClinicalTrials.gov company-name lead only +3")
    else:
        reasons.append("no active company-name trial lead found")
    if row.get("SEC cash USD") is not None:
        score += 3; reasons.append("SEC cash fact found +3")
    raw = max(1, min(100, int(round(score))))
    final = min(raw, 59)  # evidence gate until clinical and dilution checks are verified
    row["V15 raw screen score"] = raw
    row["Clinical phase verification"] = "NOT VERIFIED by automated scan"
    row["Warrants / ATM / converts"] = "NOT VERIFIED — inspect SEC filings"
    row["Fully diluted share count"] = "NOT VERIFIED"
    row["V15 evidence gate"] = "OPEN — clinical and dilution diligence incomplete"
    label = "RESEARCH LEAD — PRIMARY-SOURCE CHECK REQUIRED"
    return final, label, "; ".join(reasons) + "; capped at 59 until clinical phase and dilution are verified"

def send_report(rows, warnings, timestamp):
    sender = os.environ["GMAIL_SENDER"]
    app_password = os.environ["GMAIL_APP_PASSWORD"]
    recipient = os.getenv("REPORT_TO", "superlauge99@gmail.com")
    for row in rows:
        score, label, reason = score_company(row)
        row["V15 priority score"] = score
        row["V15 label"] = label
        row["V15 score explanation"] = reason
    rows.sort(key=lambda r: (-(r.get("V15 raw screen score") or 0), r.get("Ticker", "")))
    watch = {r.get("Ticker"): r for r in rows if r.get("Ticker") in ("ICU", "CRVO")}
    candidates = [r for r in rows if r.get("Ticker") not in ("ICU", "CRVO")]
    top = candidates[:10]

    fields = list(dict.fromkeys(k for row in rows for k in row.keys()))
    csv_buffer = io.StringIO()
    writer = csv.DictWriter(csv_buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader(); writer.writerows(rows)

    def esc(v): return html.escape(str(v if v is not None else "N/A"))
    def money(v):
        try:
            x=float(v)
            if x >= 1e9: return f"${x/1e9:.2f}B"
            if x >= 1e6: return f"${x/1e6:.1f}M"
            return f"${x:,.0f}"
        except (TypeError, ValueError): return "N/A"

    top_rows=[]
    for i,r in enumerate(top,1):
        runway=r.get("Runway months")
        runway_text=f"{float(runway):.1f} mdr. (estimat)" if runway is not None else "Ikke verificeret"
        top_rows.append(
            "<tr><td><b>#"+str(i)+" "+esc(r.get("Ticker"))+"</b><br>"+esc(r.get("Company"))+"</td>"+
            "<td><b>"+esc(r.get("V15 priority score"))+"/59</b><br>Research lead</td>"+
            "<td>"+money(r.get("Market cap USD"))+"</td><td>"+esc(runway_text)+"</td></tr>"+
            "<tr><td colspan='4' class='detail'><b>Automatisk evidens:</b> "+esc(r.get("Evidence notes"))+"<br><b>Risikoflag:</b> "+esc(r.get("Risk flags"))+"<br>Fase, sponsor, katalysatorer og fuld udvanding er endnu ikke verificeret.</td></tr>"
        )
    watch_rows=[]
    for ticker in ("ICU","CRVO"):
        r=watch.get(ticker)
        if r:
            watch_rows.append("<tr><td><b>"+ticker+"</b> — "+esc(r.get("Company"))+"</td><td>"+esc(r.get("V15 priority score"))+"/59</td><td>"+esc(r.get("Risk flags"))+"</td></tr>")
        else:
            watch_rows.append("<tr><td><b>"+ticker+"</b></td><td colspan='2'>Ikke returneret i denne scanning</td></tr>")

    fresh=sum(1 for r in rows if r.get("Cash freshness")=="Current enough for screening")
    runway_known=sum(1 for r in rows if r.get("Runway months") is not None)
    warning_html="".join("<li>"+esc(w)+"</li>" for w in warnings[:20]) or "<li>Ingen discovery-advarsler rapporteret</li>"
    html_body = """<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'><style>
    body{margin:0;background:#f1f5f9;font-family:Arial,sans-serif;color:#172033}.wrap{max-width:900px;margin:auto;padding:16px}.hero{background:#10243a;color:white;padding:24px;border-radius:12px 12px 0 0}.panel{background:white;padding:20px;border:1px solid #e2e8f0}.muted{color:#64748b}.stats{display:flex;flex-wrap:wrap;gap:10px}.stat{background:#f8fafc;padding:12px;border-radius:8px;min-width:120px}.warning{background:#fffbeb;border-left:4px solid #d97706;padding:14px;margin:18px 0}table{width:100%;border-collapse:collapse;font-size:14px}th{background:#f1f5f9;text-align:left}td,th{padding:10px;border-bottom:1px solid #e2e8f0;vertical-align:top}.detail{background:#fafafa;color:#334155;padding:8px 12px 14px}
    </style></head><body><div class='wrap'><div class='hero'><div style='letter-spacing:2px;color:#a8c7df;font-size:12px'>BIOTECH DAILY INTELLIGENCE</div><h1>V15 — Daglig biotech-rapport</h1><div>"""+esc(timestamp)+" · Europe/Copenhagen</div></div><div class='panel'>"
    html_body += "<div class='stats'><div class='stat'><b style='font-size:24px'>"+str(len(rows))+"</b><br>Analyserede selskaber</div><div class='stat'><b style='font-size:24px'>"+str(len(top))+"</b><br>Research leads fremhævet</div><div class='stat'><b style='font-size:24px'>"+str(fresh)+"</b><br>Friske cash/burn-data</div><div class='stat'><b style='font-size:24px'>"+str(runway_known)+"</b><br>Runway-estimater</div></div>"
    html_body += "<div class='warning'><b>Vigtig begrænsning:</b> Dette er en foreløbig research-shortlist — ikke en valideret top-10 investeringsrangering. Den nuværende automatiske datakilde verificerer endnu ikke klinisk fase, produkt/sponsor, katalysatordatoer, warrants, ATM, konvertible værdipapirer eller fuldt udvandet aktieantal. Derfor er alle scores begrænset til 59/100, indtil disse kontroller er gennemført. Manglende flag er ikke bevis for, at udvanding ikke findes.</div>"
    html_body += "<h2>Dagens 10 research-prioriteter</h2><p class='muted'>Sorteret efter den begrænsede automatiske screeningsevidens. Hvert selskab kræver kontrol i primærkilder.</p><table><tr><th>Selskab</th><th>Score</th><th>Markedsværdi</th><th>Runway</th></tr>"+"".join(top_rows)+"</table>"
    html_body += "<h2>Særskilt watchlist — altid overvåget</h2><table><tr><th>Ticker</th><th>Score</th><th>Aktuelle flag</th></tr>"+"".join(watch_rows)+"</table>"
    html_body += "<h2>Hvad scanneren aktuelt kontrollerer</h2><ul><li>Markedspris og markedsværdi, når Yahoo Finance leverer data.</li><li>SEC-rapporterede kontanter og et forenklet cash-flow-runway-estimat, når data er tilstrækkeligt friske.</li><li>ClinicalTrials.gov-navnesøgetræf — ikke bevis for sponsorskab eller produktrelation.</li><li>Nylige registrerings-/prospektformularer som advarsel til manuel kontrol.</li></ul>"
    html_body += "<h2>Hvad der stadig kræver udvidet kontrol</h2><ul><li>Præcis fase, endpoints, readout-tidspunkt og produkt/sponsor-relation.</li><li>Warrantantal, strike, udløb, pre-funded warrants, ATM-kapacitet, equity lines, konvertible lån og videresalgsregistreringer.</li><li>Fuldt udvandet aktieantal og kontantbeholdning efter seneste finansiering.</li><li>Insiderhandler, institutionelt ejerskab og dokumenterede katalysatorkilder.</li></ul><h2>Discovery-advarsler</h2><ul>"+warning_html+"</ul>"
    html_body += "<p class='muted' style='font-size:12px;border-top:1px solid #e2e8f0;padding-top:14px'>Automatisk screening — ikke investeringsrådgivning. Runway er et forenklet estimat baseret på SEC-data og kan overse begrænsede kontanter, finansiering efter balancedagen, milepælsbetalinger og ændringer i burn. Kontrollér væsentlige oplysninger i selskabernes filings, forsøgsregistre og officielle meddelelser. Den fulde selskabsliste og evidensnoter er vedhæftet som CSV.</p></div></div></body></html>"

    message=EmailMessage()
    message["Subject"]=f"Biotech Daily Intelligence V15 — {timestamp[:10]} — {len(rows)} selskaber"
    message["From"],message["To"]=sender,recipient
    message.set_content(f"Biotech Daily Intelligence V15 — {timestamp}; {len(rows)} selskaber analyseret. {len(top)} research leads fremhævet. ICU og CRVO vises separat. Scores er begrænset til 59, indtil klinisk fase og udvandingsstruktur er verificeret. Se HTML-rapport og vedhæftet fuld CSV.")
    message.add_alternative(html_body,subtype="html")
    message.add_attachment(csv_buffer.getvalue().encode("utf-8-sig"),maintype="text",subtype="csv",filename="biotech_daily_scan_v15.csv")
    with smtplib.SMTP_SSL("smtp.gmail.com",465,timeout=30) as smtp:
        smtp.login(sender,app_password); smtp.send_message(message)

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
