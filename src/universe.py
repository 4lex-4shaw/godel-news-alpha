"""Peer universe per target: the N index members whose regular-session 1-minute log returns are
most correlated with the target's over a recent window.

Choice (documented in README): last 60 trading days of the price sample, regular session only,
first minute of each day excluded (it carries the opening auction / overnight gap), members need
>= 80% non-missing minute returns in the window. ETFs and the target itself are excluded; only one share class per company is kept.
Also reports the universe computed on the FIRST 60 days of the sample, to show stability.
Member lists are the current (Dec-2026) S&P 500 / Nasdaq-100 constituents (survivorship caveat).
"""
import pathlib
import numpy as np, pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
REF = ROOT / "data" / "reference"


def members(index):
    if index == "SP500":
        return sorted(pd.read_csv(sorted(REF.glob("sp500_constituents_*.csv"))[-1])["Symbol"].astype(str).str.upper())
    if index == "NDX100":
        return sorted(pd.read_csv(sorted(REF.glob("ndx100_constituents_*.csv"))[-1])["symbol"].astype(str).str.upper())
    raise ValueError(index)


def correlations(rets, target, cands, days):
    d = rets.index.normalize()
    ud = pd.Index(d.unique()).sort_values()
    sel = ud[-days:] if days > 0 else ud[:(-days)]
    m = d.isin(sel)
    R = rets.loc[m]
    cands = [c for c in cands if c in R.columns and c != target]
    cov = R[cands].notna().mean()
    cands = [c for c in cands if cov[c] >= 0.8]
    c = R[cands].corrwith(R[target]).sort_values(ascending=False)
    return c, (sel[0].date(), sel[-1].date())


def pick(rets, target, index, n=10, days=60):
    c, win = correlations(rets, target, members(index), days)
    c0, win0 = correlations(rets, target, members(index), -days)
    # one line per company: drop the second share class (GOOG/GOOGL, FOX/FOXA, NWS/NWSA)
    pairs = {"GOOG": "GOOGL", "FOX": "FOXA", "NWS": "NWSA"}
    seen, keep = set(), []
    for k in c.index:
        key = pairs.get(k, k)
        key = {v: v for v in pairs.values()}.get(key, key)
        if key in seen:
            continue
        seen.add(key); keep.append(k)
    c = c.loc[keep]
    c0 = c0.loc[[k for k in c0.index if not (k in pairs and pairs[k] in c0.index and list(c0.index).index(pairs[k]) < list(c0.index).index(k)) and not (k in pairs.values() and any(a in c0.index and list(c0.index).index(a) < list(c0.index).index(k) for a, b in pairs.items() if b == k))]]
    top = c.head(n)
    early = c0.head(n)
    return dict(target=target, index=index, window=[str(win[0]), str(win[1])], days=days,
                members=list(top.index), corr={k: round(float(v), 3) for k, v in top.items()},
                early_window=[str(win0[0]), str(win0[1])], early_members=list(early.index),
                overlap_with_early=len(set(top.index) & set(early.index)),
                n_candidates=int(len(c)))
