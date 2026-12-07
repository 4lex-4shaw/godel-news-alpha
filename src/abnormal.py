"""Minute-level abnormal returns of a target vs a benchmark return series.

AR_t = r_target,t - beta_d * r_bench,t
beta_d: OLS slope estimated on the PRIOR 20 trading days (no look-ahead), using non-overlapping
5-minute log returns (reduces the asynchronous-trading attenuation of 1-minute betas). Days with
fewer than 5 prior days use the expanding prior sample; the very first day uses beta = 1.
Benchmarks: index ETF (SPY / QQQ / EWN) and the equal-weight mean of the 10 peer returns.
"""
import numpy as np, pandas as pd


def daily_betas(rt, rb, window=20, agg=5):
    df = pd.DataFrame({"t": rt, "b": rb}).dropna()
    day = df.index.normalize()
    # non-overlapping 5-minute buckets within day
    bucket = df.index.floor(f"{agg}min")
    a = df.groupby(bucket).sum(min_count=1)
    a["day"] = a.index.normalize()
    days = pd.Index(a["day"].unique()).sort_values()
    out = {}
    for i, d in enumerate(days):
        prior = days[max(0, i - window):i]
        if len(prior) == 0:
            out[d] = 1.0; continue
        x = a[a["day"].isin(prior)]
        vb = x["b"].var()
        out[d] = float(x[["t", "b"]].cov().iloc[0, 1] / vb) if vb and vb > 0 else 1.0
    return pd.Series(out)


def abnormal(rt, rb, window=20):
    betas = daily_betas(rt, rb, window)
    b = pd.Series(rt.index.normalize().map(betas), index=rt.index).astype(float)
    return rt - b * rb, betas
