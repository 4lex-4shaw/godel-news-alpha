"""Overnight study: prior regular-session close -> first minutes of the next session.

r_on(k) = log(close of bar 09:30+k-1 on day d / close of the last regular bar on prior trading day p)
for k = 5 (price at 09:35) and k = 15 (09:45). The prior close is the 15:59 bar close (12:59 on half
days); the closing auction print may fall in the 16:00 bar, which is outside the regular grid
(small, documented caveat).
Abnormal: r_target - beta_d * r_bench with beta_d the same prior-20-day 5-minute beta as intraday.
Benchmarks: index ETF and equal-weight peer universe.
Overnight news: target stories with published time in (prior session end, 09:30 on d] ET,
weekends/holidays included. A night is tagged with every category present.
"""
import numpy as np, pandas as pd

KS = [5, 15]


def overnight_returns(panel, tickers, ses_min, ses_max):
    days = list(ses_min.index)
    rows = []
    for i in range(1, len(days)):
        p, d = days[i - 1], days[i]
        pc = panel.loc[ses_max[p], tickers]
        r = {"day": d, "prev_day": p, "prev_close_time": ses_max[p] + pd.Timedelta(minutes=1)}
        for k in KS:
            t = ses_min[d] + pd.Timedelta(minutes=k - 1)
            r.update({f"{tk}__{k}": float(np.log(panel.at[t, tk] / pc[tk])) for tk in tickers})
        rows.append(r)
    return pd.DataFrame(rows)


def tag_nights(on, stories):
    s = stories.copy()
    s["t"] = s["published_et"].dt.tz_localize(None)
    cats, nstory, sent, titles = [], [], [], []
    for r in on.itertuples():
        lo, hi = r.prev_close_time, r.day + pd.Timedelta(hours=9, minutes=30)
        g = s[(s["t"] >= lo) & (s["t"] < hi)]
        cs = sorted(set(c for x in g["categories"] for c in x.split("|")))
        cats.append("|".join(cs)); nstory.append(len(g)); sent.append(int(np.sign(g["sentiment"].sum())))
        titles.append(" || ".join(g.sort_values("n_copies", ascending=False)["title"].head(3)))
    on = on.copy()
    on["categories"] = cats; on["n_stories"] = nstory; on["net_sentiment"] = sent; on["top_titles"] = titles
    return on


def _t(x):
    x = pd.Series(x).dropna()
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 and x.std(ddof=1) > 0 else np.nan


def summarize(on, col, cats):
    """Per group: directional stats, and magnitude (|abnormal|) vs nights WITHOUT that category
    (Welch t on |abn|). For TTWO almost every night has some news, so 'no_news' is not usable as a
    baseline; 'without category' is."""
    from scipy import stats
    out = []
    tags = on["categories"].fillna("").str.split("|")
    groups = [("all_nights", pd.Series(True, index=on.index)), ("no_news", on["n_stories"] == 0),
              ("any_news", on["n_stories"] > 0)]
    groups += [(c, tags.map(lambda l: c in l)) for c in cats]
    for name, m in groups:
        x = on.loc[m, col].dropna() * 1e4
        y = on.loc[~m, col].dropna() * 1e4
        if len(x) == 0:
            continue
        g = on[m]
        sg = (g.loc[g["net_sentiment"] != 0, col] * g.loc[g["net_sentiment"] != 0, "net_sentiment"]).dropna() * 1e4
        tw = stats.ttest_ind(x.abs(), y.abs(), equal_var=False).statistic if len(x) > 2 and len(y) > 2 else np.nan
        out.append(dict(group=name, n_nights=len(x), n_other=len(y), mean_bps=x.mean(), median_bps=x.median(),
                        hit_rate=(x > 0).mean(), t_stat=_t(x), mean_abs_bps=x.abs().mean(),
                        mean_abs_other_bps=y.abs().mean() if len(y) else np.nan,
                        abs_ratio=(x.abs().mean() / y.abs().mean()) if len(y) else np.nan,
                        welch_t_abs=tw, n_signed=len(sg),
                        signed_mean_bps=sg.mean() if len(sg) else np.nan, t_signed=_t(sg)))
    return pd.DataFrame(out)
