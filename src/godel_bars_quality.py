"""Quality checks for Godel bars (see docs/godel_price_bars.md).
 A) Godel 1S (POST /aggregates, seriesId 3652420 = S&P 500 index) rolled up to 1 minute vs Godel's own 1M bars.
 B) Godel daily bars (GET /bars, symbols TTWO:US/ASML:US/LLY:US, adjust=none) vs Massive minute bars rolled up to a daily RTH bar
    (box copy: data/prices/minute/YYYY-MM-DD.parquet).
Writes results/godel_bars_quality.json"""
import sys, os, json, datetime as dt, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import godel_bars_probe as g
import pandas as pd
from zoneinfo import ZoneInfo
ET = ZoneInfo('America/New_York')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
out = {}

def et(ts, unit): return pd.to_datetime(ts, unit=unit, utc=True).dt.tz_convert(ET)

# A) 1S -> 1M for the index series
A = {}
for day in ['2026-12-03', '2026-12-04']:
    nx = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
    s = pd.DataFrame(g.agg_bars(3652420, '1S', day + 'T00:00:00', nx + 'T00:00:00'))
    m = pd.DataFrame(g.agg_bars(3652420, '1M', day + 'T00:00:00', nx + 'T00:00:00'))
    s['et'] = et(s.time, 's'); m['et'] = et(m.time, 's')
    s['minute'] = s.et.dt.floor('min')
    roll = s.sort_values('time').groupby('minute').agg(o=('open', 'first'), h=('high', 'max'), l=('low', 'min'), c=('close', 'last'), n=('time', 'size'))
    j = roll.join(m.set_index('et')[['open', 'high', 'low', 'close']], how='outer')
    rth = s[(s.et.dt.time >= dt.time(9, 30)) & (s.et.dt.time < dt.time(16, 0))]
    per_min = rth.groupby(rth.et.dt.floor('min')).size()
    A[day] = dict(sec_bars=len(s), min_bars=len(m), first_sec=str(s.et.min().time()), last_sec=str(s.et.max().time()),
                  pre_0930=int((s.et.dt.time < dt.time(9, 30)).sum()), after_1600=int((s.et.dt.time >= dt.time(16, 0)).sum()),
                  rth_minutes_with_bars=int(len(per_min)), secs_per_min_median=float(per_min.median()), secs_per_min_min=int(per_min.min()), secs_per_min_max=int(per_min.max()),
                  ohlc_equal_within_second=float((s.open == s.close).mul(s.high == s.low).mean()), volume_nonzero=int((s.volume != 0).sum()),
                  rollup_matches={k: int((abs(j[a] - j[b]) < 1e-6).sum()) for k, a, b in [('open', 'o', 'open'), ('high', 'h', 'high'), ('low', 'l', 'low'), ('close', 'c', 'close')]},
                  minutes_compared=int(len(j)))
out['A_index_1S_rollup_vs_godel_1M'] = A

# B) Godel daily vs Massive minute -> daily
Bm = {}
for day in ['2026-12-03', '2026-12-04']:
    d = pd.read_parquet(os.path.join(ROOT, 'data/prices/minute', f'{day}.parquet'))
    d['et'] = pd.to_datetime(d.ts_utc).dt.tz_convert(ET)
    nx = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
    for t in ['TTWO', 'ASML', 'LLY']:
        s = d[d.ticker == t].sort_values('et')
        rth = s[(s.et.dt.time >= dt.time(9, 30)) & (s.et.dt.time < dt.time(16, 0))]
        gd = g.bars_sym(t + ':US', '1D', day + 'T00:00:00Z', nx + 'T00:00:00Z', adjust='none')[0]
        Bm[f'{day}|{t}'] = dict(
            massive_rth=dict(o=float(rth.open.iloc[0]), h=float(rth.high.max()), l=float(rth.low.min()), c=float(rth.close.iloc[-1]), v=float(rth.volume.sum())),
            godel_1d=dict(o=gd['o'], h=gd['h'], l=gd['l'], c=gd['c'], v=gd['v']),
            massive_minute_bars=int(len(s)), massive_first_et=str(s.et.iloc[0].time()), massive_last_et=str(s.et.iloc[-1].time()))
out['B_godel_daily_vs_massive_minute_daily'] = Bm
os.makedirs(os.path.join(ROOT, 'results'), exist_ok=True)
json.dump(out, open(os.path.join(ROOT, 'results/godel_bars_quality.json'), 'w'), indent=1)
print(json.dumps(out, indent=1))
