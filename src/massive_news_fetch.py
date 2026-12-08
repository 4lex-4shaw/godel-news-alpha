"""Pull Massive/Polygon (Benzinga et al.) news /v2/reference/news per ticker, resumable, append-only.

Output: data/raw/massive_news/<TICKER>.jsonl  (one JSON article per line, with _pulled_at, _query_ticker)
State : data/state/massive_news_done.json  (ticker -> list of completed month windows)
Key   : MASSIVE_API_KEY from env or /home/box/secrets/massive.env (never printed / committed).
"""
import os, sys, json, time, datetime as dt, requests
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data/raw/massive_news'); STATE = os.path.join(ROOT, 'data/state/massive_news_done.json')
BASE = 'https://api.massive.com/v2/reference/news'
START = dt.date(2021, 12, 1)
TTWO = 'APP RDDT UBER NFLX XYZ DASH GOOG AMZN MSFT META'.split()
LLY = 'MRK JNJ ABBV PFE AMGN BMY GILD VTRS VRTX INCY'.split()
ASML = 'LRCX AMAT KLAC TER MU MRVL AMD INTC AVGO MCHP'.split()
TARGETS = ['TTWO', 'ASML', 'LLY']
def key():
    k = os.environ.get('MASSIVE_API_KEY')
    if not k:
        for l in open('/home/box/secrets/massive.env'):
            if l.startswith('MASSIVE_API_KEY='): k = l.split('=', 1)[1].strip()
    return k
def months(a, b):
    d = a
    while d <= b:
        n = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        yield d, min(n, b + dt.timedelta(days=1)); d = n
def get(url, params, k):
    for i in range(8):
        try:
            r = requests.get(url, params=dict(params, apiKey=k) if params is not None else {'apiKey': k}, timeout=90)
        except requests.RequestException:
            time.sleep(2 * (i + 1)); continue
        if r.status_code == 200: return r.json()
        if r.status_code in (429, 500, 502, 503, 504): time.sleep(min(60, 3 * (i + 1))); continue
        raise RuntimeError(f'HTTP {r.status_code}: {r.text[:200]}')
    raise RuntimeError('retries exhausted')
def pull(tk, k, state):
    os.makedirs(OUT, exist_ok=True)
    done = set(state.get(tk, []))
    end = dt.date.today()
    with open(os.path.join(OUT, f'{tk}.jsonl'), 'a') as f:
        for a, b in months(START, end):
            tag = a.isoformat()
            last = (b > end)
            if tag in done and not last: continue   # always re-pull the current month
            p = dict(ticker=tk, limit=1000, order='asc', sort='published_utc',
                     **{'published_utc.gte': a.isoformat(), 'published_utc.lt': b.isoformat()})
            url, n = BASE, 0; pt = dt.datetime.utcnow().isoformat() + 'Z'
            seen = set()
            if last and os.path.exists(f.name):
                pass
            while True:
                j = get(url, p if url == BASE else None, k)
                for r in j.get('results', []):
                    r['_pulled_at'] = pt; r['_query_ticker'] = tk; f.write(json.dumps(r, ensure_ascii=False) + '\n'); n += 1
                url = j.get('next_url')
                if not url: break
            f.flush()
            if not last: state.setdefault(tk, []).append(tag); json.dump(state, open(STATE, 'w'))
            print(tk, tag, n, flush=True)
if __name__ == '__main__':
    k = key(); os.makedirs(os.path.dirname(STATE), exist_ok=True)
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    tks = sys.argv[1:] or TARGETS + TTWO + LLY + ASML
    for tk in tks: pull(tk, k, state)
