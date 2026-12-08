"""SEC EDGAR filing index (acceptance timestamps to the second, ET->UTC) for targets+peers, 2021-12 onward.
Free, no key; SEC requires a descriptive User-Agent with contact. <=10 req/s (we use ~4/s).
Output: data/raw/edgar/<TICKER>_filings.jsonl (append-only: one pull = one batch w/ _pulled_at).
"""
import os, sys, json, time, datetime as dt, requests
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data/raw/edgar'); os.makedirs(OUT, exist_ok=True)
UA = os.environ.get('SEC_UA', 'godel-news-alpha research fv5z2nvm@mail.grokbot.com')
H = {'User-Agent': UA, 'Accept-Encoding': 'gzip, deflate'}
sys.path.insert(0, os.path.dirname(__file__))
from massive_news_fetch import TTWO, LLY, ASML, TARGETS
FORMS = {'8-K', '8-K/A', '6-K', '10-K', '10-Q', '20-F', '40-F', 'S-1', '425', 'SC 13D', 'SC 13G', 'DEFA14A', 'DEF 14A', 'S-3ASR', '424B5', '424B2'}
def get(u):
    for i in range(6):
        time.sleep(0.25)
        r = requests.get(u, headers=H, timeout=60)
        if r.status_code == 200: return r.json()
        if r.status_code in (429, 403, 503): time.sleep(5 * (i + 1)); continue
        raise RuntimeError(f'{r.status_code} {u}')
def main(tks):
    ct = get('https://www.sec.gov/files/company_tickers.json')
    m = {v['ticker']: str(v['cik_str']).zfill(10) for v in ct.values()}
    m.setdefault('GOOG', m.get('GOOGL')); 
    for tk in tks:
        cik = m.get(tk)
        if not cik: print('no cik', tk); continue
        sub = get(f'https://data.sec.gov/submissions/CIK{cik}.json')
        blocks = [sub['filings']['recent']] + [get(f'https://data.sec.gov/submissions/{f["name"]}') for f in sub['filings'].get('files', []) if f['filingTo'] >= '2021-12-01']
        pt = dt.datetime.utcnow().isoformat() + 'Z'; n = 0
        with open(os.path.join(OUT, f'{tk}_filings.jsonl'), 'a') as fo:
            for b in blocks:
                for i in range(len(b['accessionNumber'])):
                    if b['filingDate'][i] < '2021-12-01' or b['form'][i] not in FORMS: continue
                    row = {k: b[k][i] for k in b if isinstance(b[k], list)}
                    row.update(_cik=cik, _ticker=tk, _pulled_at=pt,
                               _url=f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{b['accessionNumber'][i].replace('-','')}/{b['primaryDocument'][i]}")
                    fo.write(json.dumps(row) + '\n'); n += 1
        print(tk, cik, n, flush=True)
if __name__ == '__main__': main(sys.argv[1:] or TARGETS + TTWO + LLY + ASML)
