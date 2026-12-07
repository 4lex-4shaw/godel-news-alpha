"""Idiosyncratic intraday episodes and their news match.

Rolling 15-minute CAR (sum of minute AR) per target/benchmark; standardised by the standard deviation of
15-minute CAR at the same minute of day (removes the opening-volatility U-shape). An episode is a local extreme with |z| >= 3; episodes are picked greedily by
|z| and must be >= 30 minutes apart. Episode window = (end - 15 min, end].
News match: a target story whose t0 falls in [window start - 15 min, window end] (allows the story to
lead the move slightly and covers minute-rounded timestamps). Base rate = share of ALL 15-minute
windows in the same days that match >= 1 story under the same rule.
"""
import numpy as np, pandas as pd

W = 15


def find(ar, z_thr=3.0, gap=30):
    a = ar.fillna(0)
    day = a.index.normalize()
    roll = a.groupby(day).transform(lambda x: x.rolling(W, min_periods=W).sum())
    # standardise by the dispersion of 15-min CAR at the same minute of day (the open is far noisier)
    mod = roll.index.hour * 60 + roll.index.minute
    z = roll / roll.groupby(mod).transform("std")
    cand = z[z.abs() >= z_thr].abs().sort_values(ascending=False)
    taken = []
    for t in cand.index:
        if all(abs((t - u).total_seconds()) >= gap * 60 for u in taken):
            taken.append(t)
    ep = pd.DataFrame({"end": taken})
    if len(ep):
        ep["start"] = ep["end"] - pd.Timedelta(minutes=W - 1)
        ep["car_bps"] = [roll[t] * 1e4 for t in ep["end"]]
        ep["z"] = [z[t] for t in ep["end"]]
    return ep.sort_values("end").reset_index(drop=True) if len(ep) else ep, roll


def match(ep, stories, roll):
    s = stories.copy()
    s["t0"] = s["published_et"].dt.floor("1min").dt.tz_localize(None)
    s = s.sort_values("t0")
    t0 = s["t0"].values
    def hits(start, end):
        lo = np.searchsorted(t0, np.datetime64(start - pd.Timedelta(minutes=W)), "left")
        hi = np.searchsorted(t0, np.datetime64(end), "right")
        return s.iloc[lo:hi]
    rows = []
    for e in ep.itertuples():
        h = hits(e.start, e.end)
        rows.append(dict(n_news=len(h), categories="|".join(sorted(set(c for x in h["categories"] for c in x.split("|")))),
                         top_title=(h.sort_values("n_copies", ascending=False)["title"].iloc[0] if len(h) else "")))
    ep = pd.concat([ep, pd.DataFrame(rows)], axis=1) if len(ep) else ep
    # base rate on every window end (one per minute) in the sample
    ends = roll.dropna().index
    starts = ends - pd.Timedelta(minutes=W - 1)
    lo = np.searchsorted(t0, (starts - pd.Timedelta(minutes=W)).values, "left")
    hi = np.searchsorted(t0, ends.values, "right")
    base = float(((hi - lo) > 0).mean())
    # category base rates (share of windows with >=1 story of category c)
    cat_base = {}
    ex = s.assign(c=s["categories"].str.split("|")).explode("c")
    for c, g in ex.groupby("c"):
        tc = np.sort(g["t0"].values)
        l2 = np.searchsorted(tc, (starts - pd.Timedelta(minutes=W)).values, "left")
        h2 = np.searchsorted(tc, ends.values, "right")
        cat_base[c] = float(((h2 - l2) > 0).mean())
    return ep, base, cat_base
