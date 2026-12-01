"""Biotech Stock Scanner V13. Streamlit app.
Install: pip install streamlit pandas requests yfinance beautifulsoup4
Run: streamlit run biotech_stock_scanner_v13.py
"""
import re, time
from datetime import datetime
import pandas as pd
import requests
import streamlit as st
import yfinance as yf
from bs4 import BeautifulSoup

st.set_page_config(page_title='Biotech Scanner V14', page_icon='🧬', layout='wide')
SEC_TICKERS='https://www.sec.gov/files/company_tickers.json'
SEC_SUB='https://data.sec.gov/submissions/CIK{}.json'
SEC_FACTS='https://data.sec.gov/api/xbrl/companyfacts/CIK{}.json'
SEC_ARCH='https://www.sec.gov/Archives/edgar/data/{}/{}/{}'
CTG='https://clinicaltrials.gov/api/v2/studies'
YSEARCH='https://query1.finance.yahoo.com/v1/finance/search'

NASDAQ_SCREENER = "https://api.nasdaq.com/api/screener/stocks"
NASDAQ_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.nasdaq.com",
    "Referer": "https://www.nasdaq.com/",
}
BIOTECH_TERMS = (
    "biotech", "biotechnology", "biopharma", "biopharmaceutical",
    "pharmaceutical", "therapeutics", "therapeutic", "biologics",
    "biological products", "gene therapy", "cell therapy",
    "drug discovery", "life sciences"
)


# Curated public-biotech seed universe. Discovery starting point only; every
# symbol is revalidated against market data and SEC during the scan.
SEED_BIOTECH_TICKERS = """
AARD ABCL ACLX ADAG ADMA ADPT AGEN AGIO ALLO ALMS ALNY AMAM AMLX ANAB ANTX
APLS ARCT ARDX ARQT ASMB ATRA AUPH AVTX AXSM BCYC BCRX BDTX BEAM BMEA BMRN
BNTX BPMC CABA CGEM CGON CGTX CLDX CLLS CLYM CMPS CMPX CNTA CRBU CRDF CRNX
CYTK DNLI ELDN ELEV ELOX ENTA ETON EVAX EYPT FATE FDMT FGEN FOLD GPCR IMCR
IMNM IMTX INSM IOVA IRON ITCI JANX KALV KPTI KYMR KYTX LQDA MCRB MDGL MGNX
MIRM MLTX MNKD MREO MRNA NAMS NBIX NMRA NUVL NVAX OMER ORKA OVID PGEN PTGX
QURE RAPT RARE RCKT RLAY RNAC RVMD SMMT SNDX SNTI SRRK STOK SYRE TBPH TGTX
TNGX TNYA TRVI VKTX VRDN XENE XERS ZNTL ZYME
""".split()

CAP_TERMS=['at-the-market','at the market','sales agreement','equity distribution','warrant','pre-funded warrant','convertible note','resale registration','selling stockholders','registered direct','equity line','purchase notice','commitment shares','conversion price','exercise price','reverse stock split']
FORMS={'10-K','10-Q','8-K','S-1','S-3','424B3','424B5','DEF 14A'}
for k,v in {'v11_results':None,'v11_last_scan':None}.items(): st.session_state.setdefault(k,v)

def fnum(x):
    try: return float(x) if x is not None and pd.notna(x) else None
    except: return None

def money(x):
    x=fnum(x)
    if x is None:return 'N/A'
    s='-' if x<0 else ''; x=abs(x)
    return f'{s}${x/1e9:.2f}B' if x>=1e9 else (f'{s}${x/1e6:.2f}M' if x>=1e6 else f'{s}${x:,.0f}')

def headers(email): return {'User-Agent':f'BiotechScannerV13 contact {email}','Accept-Encoding':'gzip, deflate'}
def getj(url,email=None,params=None):
    r=requests.get(url,headers=headers(email) if email else {'User-Agent':'Mozilla/5.0 BiotechScannerV13'},params=params,timeout=30); r.raise_for_status(); return r.json()
def tickers(raw): return list(dict.fromkeys(x.strip().upper().replace('$','') for x in re.split(r'[,;\s]+',raw or '') if x.strip()))

@st.cache_data(ttl=3600,show_spinner=False)
def discover(term):
    d=getj(YSEARCH,params={'q':term,'quotesCount':35,'newsCount':0})
    return [{'Ticker':q.get('symbol','').upper(),'Name':q.get('shortname') or q.get('longname') or '', 'Discovery term':term} for q in d.get('quotes',[]) if q.get('quoteType')=='EQUITY' and q.get('symbol') and '^' not in q.get('symbol','') and '/' not in q.get('symbol','')]


@st.cache_data(ttl=1800, show_spinner=False)
def discover_exchange_biotech():
    """Fetch current Nasdaq screener listings across NASDAQ, NYSE and AMEX.
    Filter using company name/industry text. Public screener schema may change.
    """
    found, errors = {}, []
    for exchange in ["nasdaq", "nyse", "amex"]:
        try:
            params = {"tableonly": "true", "limit": "5000", "offset": "0",
                      "download": "true", "exchange": exchange}
            response = requests.get(NASDAQ_SCREENER, headers=NASDAQ_HEADERS,
                                    params=params, timeout=45)
            response.raise_for_status()
            rows = response.json().get("data", {}).get("rows", []) or []
            if not rows:
                errors.append(f"{exchange.upper()}: Nasdaq returned no rows")
            for item in rows:
                symbol = str(item.get("symbol") or "").strip().upper()
                name = str(item.get("name") or "").strip()
                industry = str(item.get("industry") or "").strip()
                sector = str(item.get("sector") or "").strip()
                haystack = " ".join([name, industry, sector]).lower()
                if not symbol or any(ch in symbol for ch in ".^/ "):
                    continue
                if any(term in haystack for term in BIOTECH_TERMS):
                    found.setdefault(symbol, {
                        "Ticker": symbol, "Name": name, "Industry": industry,
                        "Sector": sector, "Discovery source": f"Nasdaq screener — {exchange.upper()}",
                    })
        except Exception as exc:
            errors.append(f"{exchange.upper()}: {str(exc)[:180]}")
    return list(found.values()), errors

@st.cache_data(ttl=3600,show_spinner=False)
def secmap(email):
    d=getj(SEC_TICKERS,email)
    return {str(v['ticker']).upper():str(v['cik_str']).zfill(10) for v in d.values() if v.get('ticker') and v.get('cik_str') is not None}
@st.cache_data(ttl=1800,show_spinner=False)
def secdata(cik,email):
    return getj(SEC_FACTS.format(cik),email),getj(SEC_SUB.format(cik),email)
@st.cache_data(ttl=900,show_spinner=False)
def market(t):
    y=yf.Ticker(t)
    try:i=y.get_info()
    except:i={}
    try:
        h=y.history(period='5d'); p=float(h['Close'].dropna().iloc[-1]) if not h.empty else None
    except:p=None
    return {'Company':i.get('shortName') or i.get('longName') or t,'Price USD':p,'Market cap USD':fnum(i.get('marketCap')),'Yahoo shares':fnum(i.get('sharesOutstanding')),'Industry':i.get('industry'),'Sector':i.get('sector')}
@st.cache_data(ttl=1800,show_spinner=False)
def trials_search(company):
    return getj(CTG,params={'query.term':f'"{company}"','pageSize':30,'format':'json','sort':'LastUpdatePostDate:desc'}).get('studies',[])
@st.cache_data(ttl=1800,show_spinner=False)
def filing_text(cik,acc,doc,email):
    url=SEC_ARCH.format(int(cik),acc.replace('-',''),doc); r=requests.get(url,headers=headers(email),timeout=30); r.raise_for_status()
    soup=BeautifulSoup(r.text,'html.parser')
    for tag in soup(['script','style','ix:header']):tag.decompose()
    return url,re.sub(r'\s+',' ',soup.get_text(' ',strip=True))[:1500000]

def fact_latest(facts,tags,instant=False):
    for tag in tags:
        rows=[]
        for tax in facts.get('facts',{}).values():
            for units in tax.get(tag,{}).get('units',{}).values():
                rows += [x for x in units if x.get('end') and x.get('val') is not None and (not instant or not x.get('start'))]
        if rows:return sorted(rows,key=lambda x:(x.get('end',''),x.get('filed','')))[-1]
    return None

def financials(facts):
    """Conservative SEC cash/runway estimate; stale or ambiguous facts are not scored as healthy."""
    cash=fact_latest(facts,['CashAndCashEquivalentsAtCarryingValue','CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents'],True)
    shares=fact_latest(facts,['EntityCommonStockSharesOutstanding'],True)
    q=[]
    for tax in facts.get('facts',{}).values():
        for tag in ['NetCashProvidedByUsedInOperatingActivities','NetCashProvidedByUsedInOperatingActivitiesContinuingOperations']:
            for unit, unit_rows in tax.get(tag,{}).get('units',{}).items():
                if unit not in ('USD',):
                    continue
                q += [x for x in unit_rows if x.get('start') and x.get('end') and
                      70 <= (pd.to_datetime(x['end'])-pd.to_datetime(x['start'])).days <= 110]
    # Deduplicate overlapping tags/filings by period end, preferring the latest filing.
    byend={}
    for x in sorted(q,key=lambda x:(x.get('filed',''),x.get('accn',''))):
        byend[x['end']]=x
    periods=sorted(byend.values(),key=lambda x:x['end'])[-4:]
    net_flows=[float(x['val']) for x in periods]
    # Include positive cash flow quarters rather than averaging only loss quarters.
    avg_quarterly_net_flow=(sum(net_flows)/len(net_flows)) if net_flows else None
    quarterly_burn=max(0.0,-avg_quarterly_net_flow) if avg_quarterly_net_flow is not None else None
    c=fnum(cash.get('val')) if cash else None
    cash_date=cash.get('end') if cash else None
    cash_filed=cash.get('filed') if cash else None
    today=pd.Timestamp.now(tz='UTC').tz_localize(None).normalize()
    cash_age=int((today-pd.to_datetime(cash_date).normalize()).days) if cash_date else None
    burn_date=max((x.get('end') for x in periods),default=None)
    burn_age=int((today-pd.to_datetime(burn_date).normalize()).days) if burn_date else None
    cash_fresh=cash_age is not None and 0 <= cash_age <= 180
    burn_fresh=burn_age is not None and 0 <= burn_age <= 180
    runway=(c/quarterly_burn*3) if c is not None and c>0 and quarterly_burn and quarterly_burn>0 and cash_fresh and burn_fresh else None
    if cash_fresh and burn_fresh: freshness='Current enough for screening'
    elif cash_age is not None and cash_age>180: freshness='STALE — runway suppressed'
    else: freshness='INCOMPLETE / STALE — runway suppressed'
    return {
        'SEC cash USD':c,'SEC cash date':cash_date,'SEC cash filed date':cash_filed,
        'SEC cash age days':cash_age,'SEC cash freshness':freshness,
        'Latest burn quarter end':burn_date,'Burn data age days':burn_age,
        'SEC shares':fnum(shares.get('val')) if shares else None,
        'SEC shares date':shares.get('end') if shares else None,
        'Quarterly burn USD':quarterly_burn,'Runway months':runway
    }

def filings_from(sub):
    r=sub.get('filings',{}).get('recent',{}); cik=sub.get('cik'); out=[]
    for i,form in enumerate(r.get('form',[])):
        if form not in FORMS:continue
        acc=r.get('accessionNumber',[''])[i]; doc=r.get('primaryDocument',[''])[i]; filed=r.get('filingDate',[''])[i]
        link=SEC_ARCH.format(int(cik),acc.replace('-',''),doc) if cik and acc and doc else ''
        out.append({'Form':form,'Filed':filed,'Accession':acc,'Document':doc,'SEC link':link})
        if len(out)>=18:break
    return out

def trial_extract(company,ticker):
    out=[]
    try: studies=trials_search(company)
    except: return out
    for s in studies:
        p=s.get('protocolSection',{}); ident=p.get('identificationModule',{}); sponsor=p.get('sponsorCollaboratorsModule',{}); status=p.get('statusModule',{}); design=p.get('designModule',{})
        nct=ident.get('nctId')
        if not nct:continue
        lead=sponsor.get('leadSponsor',{}).get('name','')
        out.append({'Ticker':ticker,'NCT ID':nct,'Title':ident.get('briefTitle',''),'Sponsor':lead,'Status':status.get('overallStatus',''),'Phase':', '.join(design.get('phases',[]) or []) or 'Not specified','Enrollment':design.get('enrollmentInfo',{}).get('count'),'Primary completion':status.get('primaryCompletionDateStruct',{}).get('date'),'Has posted results':bool(s.get('hasResults')),'Trial link':f'https://clinicaltrials.gov/study/{nct}','Association':'Name-search lead — verify sponsor/product identity'})
    return out

def analyze(t, cmap, email, runway_target, read_text):
    row={'Ticker':t}; row.update(market(t)); company=row['Company']; filings=[]; triage=[]; trials=[]
    cik=cmap.get(t); row['SEC status']='No SEC CIK match'
    if cik:
        row['CIK']=cik
        try:
            facts,sub=secdata(cik,email); row.update(financials(facts)); row['SEC status']='Retrieved'; sub['cik']=str(int(cik)); filings=filings_from(sub)
            if read_text:
                for f in filings:
                    if f['Form'] not in {'S-1','S-3','424B3','424B5','8-K','10-Q','10-K','DEF 14A'} or not f['Document']:continue
                    try:
                        url,body=filing_text(cik,f['Accession'],f['Document'],email); hits=[term for term in CAP_TERMS if re.search(re.escape(term),body,re.I)]
                        if hits:triage.append({'Form':f['Form'],'Filed':f['Filed'],'SEC link':url,'Capital terms found':', '.join(hits),'Review':'Manual review required'})
                    except Exception as e:triage.append({'Form':f['Form'],'Filed':f['Filed'],'SEC link':f['SEC link'],'Capital terms found':'Extraction failed','Review':str(e)[:150]})
                    time.sleep(.1)
        except Exception as e:row['SEC error']=str(e)[:180]
    trials=trial_extract(company,t)
    risks=[]; positives=[]; pts=0; cash=fnum(row.get('SEC cash USD')); runway=fnum(row.get('Runway months'))
    if cash is None:pts+=2;risks.append('SEC cash not extracted')
    elif cash<=0:pts+=5;risks.append('No positive SEC cash balance identified')
    else:positives.append('SEC cash: '+money(cash))
    if runway is None:pts+=2;risks.append('Runway unavailable')
    cash_age=fnum(row.get('SEC cash age days'))
    burn_age=fnum(row.get('Burn data age days'))
    if cash_age is None: risks.append('SEC cash reporting date unavailable')
    elif cash_age>180: pts+=4; risks.append(f'STALE SEC cash: {cash_age:.0f} days; runway suppressed')
    if burn_age is not None and burn_age>180: risks.append(f'STALE cash-flow data: {burn_age:.0f} days; runway suppressed')
    elif runway<1:pts+=12;risks.append(f'CRITICAL: runway below 1 month ({runway:.2f} months)')
    elif runway<3:pts+=10;risks.append(f'CRITICAL: runway below 3 months ({runway:.1f} months)')
    elif runway<6:pts+=8;risks.append(f'Very short runway: {runway:.1f} months')
    elif runway<9:pts+=6;risks.append(f'Short runway: {runway:.1f} months')
    elif runway<runway_target:pts+=4;risks.append(f'Runway below target: {runway:.1f} months')
    else:positives.append(f'Estimated runway: {runway:.1f} months')
    allterms=' '.join(x['Capital terms found'].lower() for x in triage)
    if any(x in allterms for x in ['warrant','pre-funded warrant','convertible note','equity line']):pts+=6;risks.append('MATERIAL DILUTION FLAG: warrant/convertible/equity-line language found; quantify every instrument')
    if any(x in allterms for x in ['at-the-market','at the market','sales agreement','equity distribution']):pts+=6;risks.append('MATERIAL FINANCING FLAG: ATM/equity-distribution language found; check usage and remaining capacity')
    if any(x in allterms for x in ['resale registration','selling stockholders']):pts+=2;risks.append('Resale registration language found; distinguish resale from new issuance')
    if any(x['Form'] in {'S-1','S-3','424B3','424B5'} for x in filings):pts+=2;risks.append('Recent registration/prospectus requires manual review')
    if not triage:risks.append('No keyword hits is NOT proof of a clean capital structure')
    active=[x for x in trials if x['Status'] in {'RECRUITING','ACTIVE_NOT_RECRUITING','NOT_YET_RECRUITING','ENROLLING_BY_INVITATION'}]
    if not trials:pts+=2;risks.append('No trial record found by company-name search')
    elif active:positives.append(f'{len(active)} active/recruiting trial record(s); verify sponsor identity')
    else:pts+=3;risks.append('Trial records found, but none confirmed active/recruiting')
    if any(x['Has posted results'] for x in trials):risks.append('Posted results exist; read actual efficacy/safety data, not just the results flag')
    if row.get('SEC status')!='Retrieved':pts+=2;risks.append('SEC financial data not retrieved')
    evidence=sum([20 if row.get('SEC status')=='Retrieved' else 0,15 if cash is not None else 0,15 if runway is not None else 0,10 if row.get('SEC shares') is not None else 0,20 if trials else 0,10 if filings else 0,10 if row.get('Price USD') is not None and row.get('Market cap USD') is not None else 0])
    # Conservative traffic lights: green requires verified financial strength,
    # an active trial lead, enough data, and no material financing/dilution flags.
    material_financing_flag = any(k in allterms for k in ['warrant','pre-funded warrant','convertible note','equity line','at-the-market','at the market','sales agreement','equity distribution'])
    green_eligible = (pts <= 2 and evidence >= 70 and runway is not None and runway >= max(18, runway_target) and bool(active) and not material_financing_flag and row.get('SEC status') == 'Retrieved')
    colour='🔴 HIGH RISK' if pts>=12 else ('🟢 INTERESTING — VERIFY' if green_eligible else '🟡 WAIT / VERIFY')
    if evidence<55 and colour.startswith('🟢'):colour='🟡 INSUFFICIENT DATA'
    # Preliminary screen score: deliberately rewards verified inputs, not unverified trial-name matches.
    screen_score=50; score_reasons=[]
    if runway is not None:
        if runway>=24: screen_score+=20; score_reasons.append('runway >=24m +20')
        elif runway>=18: screen_score+=16; score_reasons.append('runway >=18m +16')
        elif runway>=12: screen_score+=10; score_reasons.append('runway >=12m +10')
        elif runway<6: screen_score-=18; score_reasons.append('runway <6m -18')
        else: screen_score-=8; score_reasons.append('runway 6-11m -8')
    else: screen_score-=8; score_reasons.append('runway unverified -8')
    if row.get('SEC cash freshness')=='Current enough for screening': screen_score+=8; score_reasons.append('fresh SEC cash +8')
    else: screen_score-=8; score_reasons.append('cash data stale/incomplete -8')
    if cash is not None: screen_score+=5; score_reasons.append('SEC cash value available +5')
    if any(x['Form'] in {'S-1','S-3','424B3','424B5'} for x in filings): screen_score-=5; score_reasons.append('recent registration/prospectus -5')
    if active: screen_score+=4; score_reasons.append('active trial name-search lead +4 (unverified sponsor)')
    if not trials: screen_score-=3; score_reasons.append('no trial name-search lead -3')
    screen_score=max(1,min(100,screen_score))
    screen_label='🟢 PRIORITY REVIEW' if screen_score>=75 and evidence>=70 else ('🟡 WATCH / VERIFY' if screen_score>=55 else '🔴 HIGH RISK / LOW EVIDENCE')
    row.update({'Preliminary screen score':screen_score,'Screen label':screen_label,'Score explanation':'; '.join(score_reasons),
                'Risk points':pts,'Status':colour,'Evidence completeness / 100':evidence,'Positive evidence':'; '.join(positives) or 'No strong positive evidence verified','Main risks':'; '.join(dict.fromkeys(risks)),'_filings':filings,'_triage':triage,'_trials':trials})
    return row

# ------------------------------- SIDEBAR -------------------------------
with st.sidebar:
    st.header('V14 settings')
    email=st.text_input('SEC contact email',placeholder='you@example.com')
    st.caption('A real contact email is required for SEC fair-access identification.')
    watch=st.text_input('Always include', 'ICU, CRVO')
    extra=st.text_input('Additional tickers (optional)', '')
    max_auto=st.slider('Maximum candidates to analyse',50,500,250,25)
    runway_target=st.slider('Preferred runway (months)',6,36,18,3)
    read_text=st.checkbox('Read SEC filing text for dilution keywords',True)
    if st.session_state.v11_results is not None and st.button('Clear previous scan'):
        st.session_state.v11_results=None; st.session_state.v11_last_scan=None; st.rerun()

# ------------------------------- SCANNER PAGE -------------------------
def scanner_page():
    st.title('🧬 Biotech Stock Scanner V14 — Institutional Edition')
    st.caption('Automatic candidate discovery • clinical registry leads • cash runway • SEC dilution triage')
    st.warning('Research tool only. Traffic lights are screening labels, not buy/sell advice or probabilities of clinical success. Automated extraction is incomplete.')
    st.markdown('### Start scanning')
    st.write('V13 keeps ICU and CRVO on the watchlist and searches for additional biotech candidates. When the scan finishes, the app opens the Top 5 results automatically.')
    if not email or '@' not in email or '.' not in email.split('@')[-1]:
        st.info('Enter a valid SEC contact email in the sidebar to start.')
        return
    if st.button('🚀 START SCANNING',type='primary',use_container_width=True):
        bar=st.progress(0); msg=st.empty()
        try:
            msg.write('1/3 — Refreshing live biotech candidate sources...')
            # Force fresh candidate discovery at each scan. Market/SEC/trial data
            # retain their own short caches to respect provider limits.
            discover_exchange_biotech.clear()
            discover.clear()
            terms=[
                'clinical stage biotechnology','small cap biotech',
                'biopharmaceutical clinical trial','rare disease biotechnology',
                'oncology biotechnology','cell therapy biotech',
                'gene therapy biotechnology','medical device biotechnology',
                'clinical-stage pharma','emerging biopharma',
                'orphan drug developer','RNA therapeutics',
                'precision medicine biotech','immunotherapy company',
                'European biotechnology company','European biopharma',
                'Canadian biotechnology company','Australian biotechnology company'
            ]
            candidates={}
            exchange_candidates, exchange_errors = discover_exchange_biotech()
            for item in exchange_candidates:
                candidates.setdefault(item['Ticker'], item)
            yahoo_errors=[]
            for term in terms:
                try:
                    for item in discover(term):
                        symbol=item.get('Ticker')
                        if symbol and symbol not in candidates:
                            item['Discovery source']='Yahoo Finance search'
                            candidates[symbol]=item
                except Exception as err:
                    yahoo_errors.append(f'{term}: {str(err)[:180]}')
            for symbol in SEED_BIOTECH_TICKERS:
                candidates.setdefault(symbol, {'Ticker': symbol, 'Discovery source': 'Fallback biotech seed list'})
            all_discovered=list(candidates.values())
            auto=all_discovered[:max_auto]
            symbols=list(dict.fromkeys(tickers(watch)+tickers(extra)+[x['Ticker'] for x in auto]))
            st.session_state.v11_total_discovered=len(all_discovered)
            st.session_state.v11_discovery_capped=(len(all_discovered)>len(auto))
            st.session_state.v11_discovery_count=len(auto)
            st.session_state.v11_exchange_errors=exchange_errors
            st.session_state.v11_discovery_sources=pd.DataFrame(auto)
            st.session_state.v11_yahoo_errors=yahoo_errors
            msg.write(f'Fundet {len(all_discovered)} automatiske kandidater. Analyserer {len(auto)} efter din valgte grænse + watchlist/egne tickers ({len(symbols)} i alt).')
            bar.progress(.12); msg.write('2/3 — Loading SEC company identifiers...')
            cmap=secmap(email.strip()); bar.progress(.2)
            rows=[]
            for i,t in enumerate(symbols):
                msg.write(f'3/3 — Analysing {t} ({i+1}/{len(symbols)})')
                try:rows.append(analyze(t,cmap,email.strip(),runway_target,read_text))
                except Exception as e:rows.append({'Ticker':t,'Company':t,'Status':'🔴 SCAN ERROR','Risk points':99,'Evidence completeness / 100':0,'Positive evidence':'None verified','Main risks':str(e)[:250],'_filings':[],'_triage':[],'_trials':[]})
                bar.progress(.2+.8*(i+1)/max(1,len(symbols)))
            df=pd.DataFrame(rows); df['_risk']=df['Risk points'].fillna(99); df['_ev']=df['Evidence completeness / 100'].fillna(0)
            df=df.sort_values(['_risk','_ev','Market cap USD'],ascending=[True,False,False],na_position='last').drop(columns=['_risk','_ev'])
            st.session_state.v11_results=df; st.session_state.v11_watchlist=tickers(watch); st.session_state.v11_last_scan=datetime.now().strftime('%Y-%m-%d %H:%M')
            msg.success('Scan complete — opening results...'); bar.progress(1.0); time.sleep(.4)
            st.switch_page(results)
        except Exception as e:
            msg.empty(); bar.empty(); st.error(f'Scanning failed: {e}')

# ------------------------------- RESULTS PAGE -------------------------
def results_page():
    st.title('🏆 V14 — Top biotech candidates')
    df=st.session_state.get('v11_results')
    if df is None or df.empty:
        st.info('No scan results yet. Return to Scanner and start a scan.')
        if st.button('← Scanner'):st.switch_page(scanner)
        return
    st.caption(f'Last scan: {st.session_state.get("v11_last_scan","unknown")}')
    st.info('V14 preliminary screen score is a triage aid, not a probability of success. Trial name-search hits are not sponsor/product verification; review primary filings and study data.')
    discovered_count = st.session_state.get("v11_discovery_count", 0)
    total_discovered = st.session_state.get('v11_total_discovered', discovered_count)
    capped = st.session_state.get('v11_discovery_capped', False)
    st.info(f'Frisk kandidatopdagelse: {total_discovered} kandidater fundet fra børsoversigter og Yahoo-søgninger. {discovered_count} blev analyseret i denne scanning.')
    if capped:
        st.warning('Kandidatlisten var større end analysegrænsen. Hæv "Maximum candidates to analyse" i sidepanelet for at analysere flere.')
    exchange_errors = st.session_state.get("v11_exchange_errors", [])
    if exchange_errors:
        with st.expander(f'Børsdata-fejl ({len(exchange_errors)})'):
            for error in exchange_errors:
                st.write(error)
    yahoo_errors = st.session_state.get("v11_yahoo_errors", [])
    if yahoo_errors:
        with st.expander(f'Yahoo-søgefejl ({len(yahoo_errors)})'):
            for error in yahoo_errors:
                st.write(error)
    st.caption('Kandidatfinder: aktuelle NASDAQ/NYSE/AMEX-screenerlister plus friske Yahoo-søgninger på amerikanske og internationale biotech-termer. International dækning er søgebaseret og ikke komplet; udenlandske selskaber kan mangle SEC-data. Klassifikationen kan give fejlmatch.')
    watchlist = st.session_state.get('v11_watchlist', ['ICU','CRVO'])
    watch_df = df[df['Ticker'].isin(watchlist)]
    st.subheader('Your watchlist — always shown separately')
    if watch_df.empty:
        st.info('No watchlist tickers were returned in this scan.')
    for _,r in watch_df.iterrows():
        with st.container(border=True):
            a,b,c=st.columns([1,2.5,1.2])
            a.markdown(f'### {r.get("Ticker","")}'); a.markdown(f'**{r.get("Status","")}**')
            b.markdown(f'**{r.get("Company","Unknown")}**'); b.write(r.get('Positive evidence','')); b.caption('Main risks: '+str(r.get('Main risks','')))
            c.metric('Runway',f'{r.get("Runway months"):.2f} mo.' if pd.notna(r.get('Runway months')) else 'N/A'); c.metric('SEC cash',money(r.get('SEC cash USD')))
    st.subheader('Top 5 new candidates — excluding watchlist')
    candidates = df[~df['Ticker'].isin(watchlist)].head(5)
    for rank,(_,r) in enumerate(candidates.iterrows(),1):
        with st.container(border=True):
            a,b,c=st.columns([1,2.5,1.2])
            a.markdown(f'### #{rank} {r.get("Ticker","")}'); a.markdown(f'**{r.get("Status","")}**')
            b.markdown(f'**{r.get("Company","Unknown")}**'); b.write(r.get('Positive evidence','')); b.caption('Main risks: '+str(r.get('Main risks','')))
            c.metric('Preliminary score',f'{int(r.get("Preliminary screen score",0) or 0)}/100'); c.metric('Evidence completeness',f'{int(r.get("Evidence completeness / 100",0) or 0)}/100'); c.metric('Runway',f'{r.get("Runway months"):.2f} mo.' if pd.notna(r.get('Runway months')) else 'N/A'); c.metric('Market cap',money(r.get('Market cap USD')))
    st.subheader('Discovery audit — where candidates came from')
    source_df = st.session_state.get('v11_discovery_sources')
    if source_df is not None and not source_df.empty:
        st.dataframe(source_df, use_container_width=True, hide_index=True)
    st.subheader('All scanned candidates')
    cols=[x for x in ['Ticker','Company','Screen label','Preliminary screen score','Status','Risk points','Evidence completeness / 100','Price USD','Market cap USD','SEC cash USD','Runway months','SEC shares','SEC shares date','Main risks'] if x in df.columns]
    st.dataframe(df[cols],use_container_width=True,hide_index=True)
    export=df.drop(columns=['_filings','_triage','_trials'],errors='ignore')
    st.download_button('⬇️ Download full scan CSV',export.to_csv(index=False).encode(), 'biotech_v13_results.csv','text/csv')
    st.subheader('Detailed company analysis')
    opts=[f'{r.Ticker} — {r.Company}' for _,r in df.iterrows()]
    chosen=st.selectbox('Select company',opts); ticker=chosen.split(' — ',1)[0]; row=df[df.Ticker==ticker].iloc[0]
    a,b,c,d=st.columns(4); a.metric('Price',money(row.get('Price USD'))); b.metric('Market cap',money(row.get('Market cap USD'))); c.metric('SEC cash',money(row.get('SEC cash USD'))); d.metric('Runway',f'{row.get("Runway months"):.1f} months' if pd.notna(row.get('Runway months')) else 'N/A')
    st.write('**Preliminary score:** '+str(row.get('Preliminary screen score','N/A'))+' — '+str(row.get('Screen label','')))
    st.write('**Score explanation:** '+str(row.get('Score explanation','')))
    st.write('**Positive evidence:** '+str(row.get('Positive evidence',''))); st.write('**Main risks:** '+str(row.get('Main risks','')))
    st.write(f'**SEC shares:** {money(row.get("SEC shares"))} (date: {row.get("SEC shares date") or "unknown"}) | **Yahoo shares:** {money(row.get("Yahoo shares"))}')
    st.warning('This screen does not establish fully diluted shares. Reconcile warrants, pre-funded warrants, options, convertibles, ATM capacity, resale registrations and subsequent issuance manually.')
    for title,key in [('SEC filing inventory','_filings'),('Dilution keyword triage','_triage'),('ClinicalTrials.gov registry leads','_trials')]:
        with st.expander(title,expanded=(key=='_triage')):
            data=row.get(key,[]) or []
            if data:
                dd=pd.DataFrame(data); linkcol='SEC link' if 'SEC link' in dd.columns else ('Trial link' if 'Trial link' in dd.columns else None)
                st.dataframe(dd,use_container_width=True,hide_index=True,column_config={linkcol:st.column_config.LinkColumn('Open source')} if linkcol else None)
            else:st.info('No records returned. Missing results do not prove that no filing, financing or trial exists.')
    st.subheader('Manual fully diluted share worksheet')
    st.caption('Enter incremental shares only. Do not double-count shares already included in basic shares.')
    base=fnum(row.get('SEC shares')) or fnum(row.get('Yahoo shares')) or 0.0
    x,y,z=st.columns(3)
    with x:basic=st.number_input('Basic shares',min_value=0.0,value=float(base),step=100000.0,key=f'basic_{ticker}'); warrants=st.number_input('Warrant shares',min_value=0.0,value=0.0,step=100000.0,key=f'warr_{ticker}')
    with y:pref=st.number_input('Pre-funded warrants',min_value=0.0,value=0.0,step=100000.0,key=f'pref_{ticker}'); options=st.number_input('Options / RSUs',min_value=0.0,value=0.0,step=100000.0,key=f'opt_{ticker}')
    with z:conv=st.number_input('Convertible shares estimate',min_value=0.0,value=0.0,step=100000.0,key=f'conv_{ticker}'); atm=st.number_input('Remaining ATM shares estimate',min_value=0.0,value=0.0,step=100000.0,key=f'atm_{ticker}')
    diluted=basic+warrants+pref+options+conv+atm; dilution=(diluted-basic)/basic*100 if basic else 0
    p,q=st.columns(2); p.metric('Worksheet fully diluted shares',f'{diluted:,.0f}'); q.metric('Potential dilution vs basic',f'{dilution:.1f}%')
    st.subheader('Market-cap sensitivity (not a price target)')
    mcap=fnum(row.get('Market cap USD')) or 0; price=fnum(row.get('Price USD')) or 0
    if mcap>0 and diluted>0:
        sens=[]
        for mult in [2,3,5,10]:
            eq=mcap*mult; sens.append({'Scenario':f'{mult}x current market cap','Equity value USD':eq,'Price/basic shares USD':eq/basic if basic else None,'Price/worksheet diluted shares USD':eq/diluted,'Multiple vs current price':eq/diluted/price if price>0 else None})
        st.dataframe(pd.DataFrame(sens),use_container_width=True,hide_index=True)
    else:st.info('Market cap or share count unavailable.')
    st.subheader('Diligence checklist')
    items=['Reconcile basic shares to latest 10-Q/10-K and subsequent 8-Ks.','List every warrant series: quantity, strike, expiry, reset, cashless terms and blockers.','Separate pre-funded warrants from ordinary warrants.','Reconcile ATM authorization, shares sold, proceeds, fees and remaining capacity.','Distinguish resale registrations from new primary issuance.','Model convertible notes using discounts, floors, caps and accrued interest.','Read clinical endpoints, effect size, confidence intervals, p-values and adverse events.','Verify trial sponsor, collaborator and product relationship.','Verify FDA designations and approvals in official primary documents.','Check revenue, reimbursement, gross margin, repeat orders and customer concentration.','Check reverse splits, listing compliance, liquidity and bid-ask spread.']
    for i,item in enumerate(items):st.checkbox(item,key=f'check_{ticker}_{i}')
    if st.button('← Back to scanner',use_container_width=True):st.switch_page(scanner)

# st.navigation + st.switch_page retain session state across internal page changes.
scanner=st.Page(scanner_page,title='Scanner',icon='🧬',url_path='scanner')
results=st.Page(results_page,title='Top 5 results',icon='🏆',url_path='results')
pg=st.navigation([scanner,results],position='hidden')
pg.run()
