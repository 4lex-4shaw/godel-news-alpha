"""Intraday news event study on minute abnormal returns.

Event time t0 = Godel publishedAt floored to the minute (ET). Only stories published during the
regular session (09:30 <= t < session end) are intraday events. The return of bar t0 (close(t0) /
close(t0-1)) is the first post-event return, so CAR(h) = sum AR over bars t0 .. t0+h-1, i.e. the
move from the last price before the story minute to h minutes later. An event enters horizon h
only if t0+h-1 is still inside the same session (no overnight carry).

Event de-duplication: per (target, category) an event is "fresh" if no story of the same category
hit in the prior 60 minutes; stories of one category in the same minute collapse to one event.
"all_news" pools every story with a 30-minute freshness rule.

Stats per (category, horizon): n, mean / median CAR (bps), hit rate (CAR > 0), t-stat
(mean / (sd/sqrt(n))), mean |CAR| vs the unconditional mean |CAR_h| over all session minutes in
the same coverage window (ratio + t-stat of |CAR| - baseline), and sentiment-signed CAR
(CAR * headline sentiment sign; only events with non-zero lexicon sentiment).
"""
import numpy as np, pandas as pd

HORIZONS = [1, 5, 15, 30, 60]
PATH = range(-30, 61)


def make_events(stories, session_min, session_max, fresh_min=60, all_fresh_min=30):
    s = stories.copy()
    s["t0"] = s["published_et"].dt.floor("1min").dt.tz_localize(None)
    s["day"] = s["t0"].dt.normalize()
    s = s[s["day"].isin(session_min.index)]
    smin = s["day"].map(session_min); smax = s["day"].map(session_max)
    s = s[(s["t0"] >= smin) & (s["t0"] <= smax)]
    ev = []
    ex = s.assign(category=s["categories"].str.split("|")).explode("category")
    for cat, g in list(ex.groupby("category")) + [("all_news", s.assign(category="all_news"))]:
        g = g.sort_values("t0")
        fm = all_fresh_min if cat == "all_news" else fresh_min
        last = None
        for r in g.itertuples():
            if last is not None and (r.t0 - last) < pd.Timedelta(minutes=fm):
                if r.t0 != last:
                    continue
                continue                        # same-minute duplicate
            ev.append(dict(category=cat, t0=r.t0, story_id=r.story_id, title=r.title, sentiment=r.sentiment,
                           n_copies=r.n_copies, lang=r.lang))
            last = r.t0
    return pd.DataFrame(ev)


def car_table(ar, events, session_max):
    """For each event: CAR at each horizon and the path from -30..+60 (cum from t0)."""
    idx = ar.index
    pos = pd.Series(np.arange(len(idx)), index=idx)
    day = idx.normalize()
    cum = ar.fillna(0).cumsum().values
    dayv = day.values
    rows, paths = [], []
    for e in events.itertuples():
        if e.t0 not in pos.index:
            continue
        p = pos[e.t0]
        base = cum[p - 1] if p > 0 else 0.0   # global cum through bar t0-1 (first bar of a day has AR=0)
        r = {"category": e.category, "t0": e.t0, "sentiment": e.sentiment, "title": e.title}
        for h in HORIZONS:
            q = p + h - 1
            r[f"car_{h}"] = (cum[q] - base) if q < len(idx) and dayv[q] == dayv[p] else np.nan
        q = p - 31
        r["pre_30"] = (base - cum[q]) if q >= 0 and dayv[q] == dayv[p] else np.nan
        rows.append(r)
        pth = {}
        for k in PATH:
            q = p + k - 1
            pth[k] = (cum[q] - base) if 0 <= q < len(idx) and dayv[q] == dayv[p] else np.nan
        paths.append(pth)
    return pd.DataFrame(rows), pd.DataFrame(paths)


def baseline_abs(ar, mask):
    """Unconditional mean |CAR_h| over every session minute (within mask days) where h fits."""
    out = {}
    a = ar.fillna(0)
    day = ar.index.normalize()
    for h in HORIZONS:
        roll = a.groupby(day).transform(lambda x: x[::-1].rolling(h, min_periods=h).sum()[::-1])
        v = roll[mask].dropna()
        out[h] = float(v.abs().mean())
    return out


def _t(x):
    x = pd.Series(x).dropna()
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 and x.std(ddof=1) > 0 else np.nan


def summarize(cars, base_abs):
    out = []
    for cat, g in cars.groupby("category"):
        for h in HORIZONS:
            x = g[f"car_{h}"].dropna() * 1e4
            if len(x) == 0:
                continue
            sg = (g.loc[g["sentiment"] != 0, f"car_{h}"] * g.loc[g["sentiment"] != 0, "sentiment"]).dropna() * 1e4
            ab = x.abs()
            b = base_abs[h] * 1e4
            nd = g.loc[g[f"car_{h}"].notna(), "t0"].dt.normalize().nunique()
            out.append(dict(category=cat, horizon=h, n=len(x), n_days=nd, mean_bps=x.mean(), median_bps=x.median(),
                            hit_rate=(x > 0).mean(), t_stat=_t(x), mean_abs_bps=ab.mean(), base_abs_bps=b,
                            abs_ratio=ab.mean() / b if b else np.nan, t_abs=_t(ab - b),
                            n_signed=len(sg), signed_mean_bps=sg.mean() if len(sg) else np.nan, t_signed=_t(sg)))
    return pd.DataFrame(out)
