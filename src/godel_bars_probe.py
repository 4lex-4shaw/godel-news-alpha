"""Probe Godel price-bar depth (1S / 1M / 1D) for TTWO:US, ASML:US, LLY:US.

Two bar endpoints exist:
  * GET  /v1-beta/bars        (current)   - keyed by symbol, e.g. TTWO:US. 1S/1M/1H need the "Intraday Price History" add-on (403 not_entitled without it).
  * POST /v1-beta/aggregates  (deprecated) - keyed by an opaque numeric seriesId. No public endpoint maps a symbol to a seriesId.
Key: GODEL_API_KEY from env or /home/box/secrets/godel.env (never printed). Rate limit 60 req/min; this client paces itself at ~1.1 s.
Usage: python3 src/godel_bars_probe.py            (runs the probes below, prints a summary, writes nothing secret)
"""
import os, sys, json, time, datetime as dt, requests

B = 'https://api.godelterminal.com/v1-beta'
SYMS = ['TTWO:US', 'ASML:US', 'LLY:US']
PACE = float(os.environ.get("GODEL_PACE", "1.1"))
_last = [0.0]

def key():
    k = os.environ.get('GODEL_API_KEY')
    if not k:
        for l in open('/home/box/secrets/godel.env'):
            if l.startswith('GODEL_API_KEY='): k = l.split('=', 1)[1].strip()
    return k
H = {'Authorization': 'Bearer ' + key(), 'Content-Type': 'application/json'}

def call(method, path, **kw):
    for i in range(6):
        wait = PACE - (time.time() - _last[0])
        if wait > 0: time.sleep(wait)
        _last[0] = time.time()
        try:
            r = requests.request(method, B + path, headers=H, timeout=90, **kw)
        except requests.RequestException:
            time.sleep(3); continue
        if r.status_code == 429:
            time.sleep(int(r.headers.get('Retry-After', 5)) + 1); continue
        try: return r.status_code, r.json()
        except Exception: return r.status_code, r.text[:300]
    return 'fail', None

def iso(t, unit='ms'):  # /bars stamps are unix ms (can be < 1e11 before 1973-03); /aggregates stamps are unix s
    if unit == 'ms': t = t / 1000
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat()

def bars_sym(sym, freq, frm, stop, adjust='none'):
    """GET /bars -> list of bars (t in ms) or ('error', detail)."""
    st, j = call('GET', '/bars', params=dict(symbols=sym, freq=freq, adjust=adjust, **{'from': frm, 'stop': stop}))
    if st != 200 or not isinstance(j, dict) or 'assets' not in j:
        return ('error', st, (j.get('detail') if isinstance(j, dict) else j))
    out = []
    for a in j['assets']: out += a.get('bars', [])
    while j.get('nextCursor'):
        st, j = call('GET', '/bars', params=dict(symbols=sym, freq=freq, adjust=adjust, cursor=j['nextCursor'], **{'from': frm, 'stop': stop}))
        for a in j.get('assets', []): out += a.get('bars', [])
    return out

def agg(sid, res, frm, to):
    st, j = call('POST', '/aggregates', json=dict(seriesId=sid, **{'from': frm, 'to': to, 'resolution': res}))
    return st, j

def uts(s): return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())

def agg_bars(sid, res, a, b):
    """POST /aggregates -> sorted list of bars (time in unix s). Range is inclusive [from, to].
    Caps at 25,000 bars per response, keeping the NEWEST ones, with no cursor and no error flag."""
    st, j = agg(sid, res, uts(a), uts(b))
    if st != 200 or not isinstance(j, dict) or j.get('data') is None:
        return ('error', st, j)
    return sorted(j['data'], key=lambda x: x['time'])

RESULTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'state', 'godel_bars_probe.json')

def load_results():
    return json.load(open(RESULTS)) if os.path.exists(RESULTS) else {}

def save_result(k, v):
    os.makedirs(os.path.dirname(RESULTS), exist_ok=True)
    r = load_results(); r[k] = v
    tmp = RESULTS + '.tmp'
    json.dump(r, open(tmp, 'w'), indent=1, default=str); os.replace(tmp, RESULTS)

def scan_earliest(key, fetch, start, end):
    """Resumable forward scan by month, then by day inside the first month that has bars.
    fetch(('month'|'day', a, b)) -> bar count (or None on error). Progress is checkpointed to RESULTS after every window,
    so a rerun continues where it stopped. Returns the first date with bars (date) or None."""
    res = load_results().get(key, {})
    if res.get('done'):
        return res.get('earliest')
    end = dt.date.fromisoformat(end)
    d = dt.date.fromisoformat(res.get('next_month', start))
    first_month = res.get('first_month')
    while first_month is None and d < end:
        nm = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        n = fetch(('month', d, min(nm, end)))
        if n is None: raise RuntimeError('fetch error; rerun to resume')
        if n > 0: first_month = d.isoformat()
        res['next_month'] = nm.isoformat(); res['first_month'] = first_month
        r = load_results(); r[key] = res; save_result(key, res)
    if first_month is None:
        res['done'] = True; res['earliest'] = None; save_result(key, res); return None
    fm = dt.date.fromisoformat(first_month)
    nm = (fm.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    x = dt.date.fromisoformat(res.get('next_day', first_month))
    while x < min(nm, end):
        n = fetch(('day', x, x + dt.timedelta(days=1)))
        if n is None: raise RuntimeError('fetch error; rerun to resume')
        if n > 0:
            res['done'] = True; res['earliest'] = x.isoformat(); save_result(key, res); return x.isoformat()
        x += dt.timedelta(days=1)
        res['next_day'] = x.isoformat(); save_result(key, res)
    res['done'] = True; res['earliest'] = None; save_result(key, res); return None

def count_agg(sid, res):
    def f(w):
        _, a, b = w
        r = agg_bars(sid, res, a.isoformat() + 'T00:00:00', b.isoformat() + 'T00:00:00')
        return len(r) if isinstance(r, list) else None
    return f

def count_sym_daily(sym):
    def f(w):
        _, a, b = w
        r = bars_sym(sym, '1D', a.isoformat() + 'T00:00:00Z', b.isoformat() + 'T00:00:00Z', adjust='none')
        return len(r) if isinstance(r, list) else None
    return f

if __name__ == '__main__':
    today = dt.date.today().isoformat()
    # 1) symbol-keyed daily history (GET /bars, freq 1D): works without the intraday add-on
    for sym in SYMS:
        print(sym, 'earliest 1D (GET /bars):', scan_earliest(f'daily|{sym}', count_sym_daily(sym), '1960-01-01', today), flush=True)
    # 2) symbol-keyed intraday entitlement check
    for freq in ['1S', '1M']:
        r = bars_sym('TTWO:US', freq, '2026-12-04T14:30:00Z', '2026-12-04T15:00:00Z')
        print('GET /bars', freq, r if not isinstance(r, list) else len(r), flush=True)
    # 3) deprecated aggregates needs a seriesId. 3652420 = S&P 500 index (docs example), not one of the 3 stocks.
    for sid in [int(a) for a in sys.argv[1:]] or [3652420]:
        for res in ['1S', '1M', '1D']:
            print('aggregates seriesId', sid, res, 'earliest:', scan_earliest(f'agg|{sid}|{res}', count_agg(sid, res), '2000-01-01', today), flush=True)
