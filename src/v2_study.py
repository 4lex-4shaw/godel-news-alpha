"""v2 stage B: second-level event study, minute betas, overnight study, tables -> results/<date>/.

Abnormal return over [t0, t0+h]:  AR_h = r_target - beta_d * r_bench,  r = log(P(t0+h)/P(t0)) with P the
forward-filled last regular-session 1-second close before the time. Benchmarks: (a) index ETF (SPY for TTWO/LLY,
QQQ for ASML) and (b) the equal-weight mean of the 10 universe members' log returns over the same window.
beta_d: prior-20-trading-day OLS on non-overlapping 5-minute returns (minute flat files), as in v1.
"""
import json, gzip, sys, pathlib, datetime as dt
import numpy as np, pandas as pd
from scipy import stats
from .v2_common import ROOT, DER, TARGETS, days, day_close_panel, EARLY_CLOSES
from .v2_events import OFFS, session

H = [10, 30, 60, 300, 900, 1800, 3600]
HL = {10: "10s", 30: "30s", 60: "1m", 300: "5m", 900: "15m", 1800: "30m", 3600: "60m"}
NOT_NEWS = {"auto_filler", "options_activity", "short_interest"}     # machine-generated, excluded from all_news
FRESH = {"all_news": 30}
SEC = ROOT / "data/prices/seconds"


# ---------------------------------------------------------------- prices
def sample_box(q):
    """Same rule as seconds_sample_pc.py for tickers fetched via REST on the box."""
    out = []
    for (t, d), g in q.groupby(["ticker", "date"]):
        src = t
        if t == "XYZ" and d <= "2025-01-20": src = "SQ"
        p = SEC / src / f"{d}.csv.gz"
        if not p.exists():
            out.append(pd.DataFrame({"ticker": t, "date": d, "ms": g.ms.values, "price": np.nan})); continue
        s = pd.read_csv(p)
        ts = s["t"].to_numpy(); cs = s["c"].to_numpy()
        o = g.open_ms.values; m = g.ms.values
        lo = np.searchsorted(ts, o, "left"); k = np.searchsorted(ts, m - 1000, "right") - 1
        pr = np.where((k >= lo) & (k >= 0), cs[np.clip(k, 0, max(len(cs) - 1, 0))] if len(cs) else np.nan, np.nan)
        out.append(pd.DataFrame({"ticker": t, "date": d, "ms": m, "price": pr}))
    return pd.concat(out, ignore_index=True)


def load_prices():
    cache = DER / "seconds_prices.parquet"
    if cache.exists():
        return pd.read_parquet(cache)
    q = pd.read_parquet(DER / "seconds_queries_all.parquet")
    pc = pd.read_csv(DER / "seconds_samples_pc.csv.gz", dtype={"ticker": str, "date": str})
    pc = pc[~((pc.ticker == "XYZ") & (pc.date <= "2025-01-20"))]
    rest_q = q[~q.ticker.isin(set(pc.ticker)) | ((q.ticker == "XYZ") & (q.date <= "2025-01-20"))]
    bx = sample_box(rest_q)
    p = pd.concat([pc[["ticker", "date", "ms", "price"]], bx], ignore_index=True)
    p.to_parquet(cache, index=False)
    return p


def minute_panel(tickers):
    cache = DER / "minute_panel.parquet"
    if cache.exists():
        return pd.read_parquet(cache)
    parts = [day_close_panel(d, tickers) for d in days()]
    p = pd.concat(parts).sort_index().astype("float64")
    p.to_parquet(cache)
    return p


def daily_betas(rt, rb, window=20, agg=5):
    df = pd.DataFrame({"t": rt, "b": rb}).dropna()
    a = df.groupby(df.index.floor(f"{agg}min")).sum(min_count=1)
    a["day"] = a.index.normalize()
    g = {d: x for d, x in a.groupby("day")}
    dl = sorted(g); out = {}
    for i, d in enumerate(dl):
        prior = dl[max(0, i - window):i]
        if not prior: out[d] = 1.0; continue
        x = pd.concat([g[p] for p in prior])
        vb = x["b"].var()
        out[d] = float(x[["t", "b"]].cov().iloc[0, 1] / vb) if vb and vb > 0 else 1.0
    s = pd.Series(out); s.index = s.index.strftime("%Y-%m-%d")
    return s


# ---------------------------------------------------------------- stats helpers
def tstat(x):
    x = pd.Series(x).dropna()
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 and x.std(ddof=1) > 0 else np.nan


def clustered(x, g):
    """Mean, day-clustered SE t and two-sided p (t dist, G-1 df)."""
    d = pd.DataFrame({"x": x, "g": g}).dropna()
    n, G = len(d), d.g.nunique()
    if n < 3 or G < 3: return np.nan, np.nan
    m = d.x.mean(); e = (d.x - m).groupby(d.g).sum()
    se = np.sqrt((e ** 2).sum() * G / (G - 1)) / n
    if se == 0: return np.nan, np.nan
    t = m / se
    return float(t), float(2 * stats.t.sf(abs(t), G - 1))


def bh(p):
    p = np.asarray(p, float); q = np.full_like(p, np.nan); ok = ~np.isnan(p)
    if ok.sum() == 0: return q
    pv = p[ok]; o = np.argsort(pv); m = len(pv)
    r = pv[o] * m / (np.arange(m) + 1)
    r = np.minimum.accumulate(r[::-1])[::-1]
    qq = np.empty(m); qq[o] = np.minimum(r, 1); q[ok] = qq
    return q


# ---------------------------------------------------------------- intraday
def window_returns(P, keys, tick, offs_from, offs_to):
    """log return of ticker between offsets for each (day, t0_ms)."""
    a = P.get((tick, offs_from)); b = P.get((tick, offs_to))
    return np.log(b / a)


def build_lookup(prices):
    pr = prices.set_index(["ticker", "ms"])["price"]
    pr = pr[~pr.index.duplicated()]
    return pr


def returns_for(pr, tick, t0, o1, o2):
    i1 = pd.MultiIndex.from_arrays([np.repeat(tick, len(t0)), t0 + o1 * 1000])
    i2 = pd.MultiIndex.from_arrays([np.repeat(tick, len(t0)), t0 + o2 * 1000])
    a = pr.reindex(i1).to_numpy(); b = pr.reindex(i2).to_numpy()
    return np.log(b / a)


def abnormal_paths(pr, target, members, etf, times, betas):
    """times: DataFrame(day, t0_ms, end_ms). Returns DataFrame with ar_<bench>_<h>, raw returns, pre drift."""
    t0 = times.t0_ms.to_numpy(); out = pd.DataFrame(index=times.index)
    windows = [(0, h) for h in H] + [(-300, 0), (-60, 0)]
    for o1, o2 in windows:
        lab = HL[o2] if o1 == 0 else f"pre{-o1}s"
        valid = (t0 + o2 * 1000 <= times.end_ms.to_numpy())
        rt = returns_for(pr, target, t0, o1, o2)
        re_ = returns_for(pr, etf, t0, o1, o2)
        rm = np.vstack([returns_for(pr, m, t0, o1, o2) for m in members])
        cnt = np.sum(~np.isnan(rm), 0)
        with np.errstate(all="ignore"):
            ru = np.where(cnt >= 6, np.nansum(rm, 0) / np.maximum(cnt, 1), np.nan)
        be = times.day.map(betas["etf"]).to_numpy(); bu = times.day.map(betas["univ"]).to_numpy()
        out[f"raw_{lab}"] = np.where(valid, rt, np.nan)
        out[f"ar_ETF_{lab}"] = np.where(valid, rt - be * re_, np.nan)
        out[f"ar_UNIV_{lab}"] = np.where(valid, rt - bu * ru, np.nan)
    return out


def fresh_events(st, cat_col="categories"):
    """per category: drop events with a same-category event in the prior 60 min (all_news: 30)."""
    rows = []
    ex = st.assign(category=st[cat_col].str.split("|")).explode("category")
    groups = list(ex.groupby("category"))
    groups.append(("all_news", st[~st[cat_col].str.split("|").map(lambda l: set(l) <= NOT_NEWS).astype(bool).values].assign(category="all_news")))
    for cat, g in groups:
        g = g.sort_values("t0_ms"); fm = FRESH.get(cat, 60) * 60000; last = None
        for r in g.itertuples():
            if last is not None and r.t0_ms - last < fm:
                continue
            rows.append(r._asdict() | {"category": cat}); last = r.t0_ms
    return pd.DataFrame(rows)


def summarize(ev, base, target, source_label):
    out = []
    for bench in ["ETF", "UNIV"]:
        for h in H:
            col = f"ar_{bench}_{HL[h]}"
            b = base[col].dropna() * 1e4
            babs = b.abs().mean()
            for cat, g in ev.groupby("category"):
                x = g[col] * 1e4; ok = x.notna()
                if ok.sum() < 5: continue
                x = x[ok]; dd = g.loc[ok, "day"]
                t_c, p_c = clustered(x.values, dd.values)
                ab = x.abs() - babs
                ta, pa = clustered(ab.values, dd.values)
                sg = g.loc[ok & (g.sentiment != 0)]
                sv = sg[col] * sg.sentiment * 1e4
                ts, ps = clustered(sv.values, sg.day.values) if len(sv) >= 5 else (np.nan, np.nan)
                out.append(dict(target=target, source=source_label, bench=bench, category=cat, horizon=HL[h], h_s=h,
                                n=int(len(x)), n_days=int(dd.nunique()), mean_bps=x.mean(), median_bps=x.median(),
                                hit_rate=(x > 0).mean(), t_iid=tstat(x), t_day=t_c, p=p_c,
                                mean_abs_bps=x.abs().mean(), base_abs_bps=babs, abs_ratio=x.abs().mean() / babs,
                                t_abs_day=ta, p_abs=pa, n_signed=len(sv), signed_mean_bps=sv.mean() if len(sv) else np.nan,
                                t_signed_day=ts, p_signed=ps))
    return pd.DataFrame(out)


# ---------------------------------------------------------------- overnight
KS = [1, 5, 15, 30]


def overnight(panel, target, etf, members, betas, stories):
    dl = days(); rows = []
    idx = panel.index
    day_of = idx.strftime("%Y-%m-%d")
    first = pd.Series(np.arange(len(idx)), index=idx).groupby(day_of).agg(["min", "max"])
    for i in range(1, len(dl)):
        p, d = dl[i - 1], dl[i]
        if p not in first.index or d not in first.index: continue
        pc = panel.iloc[first.loc[p, "max"]]
        r = dict(day=d, prev_day=p)
        for k in KS:
            op = panel.iloc[first.loc[d, "min"] + k - 1]
            lr = np.log(op / pc)
            lr[members] = lr[members].where(lr[members].abs() < 0.3)   # drop split days (unadjusted prices) for peers
            ru = lr[members].mean() if lr[members].notna().sum() >= 6 else np.nan
            r[f"raw_{k}"] = lr[target]
            r[f"ab_ETF_{k}"] = lr[target] - betas["etf"].get(d, 1.0) * lr[etf]
            r[f"ab_UNIV_{k}"] = lr[target] - betas["univ"].get(d, 1.0) * ru
        rows.append(r)
    on = pd.DataFrame(rows)
    s = stories.copy()
    cats, nst, sent, titles = [], [], [], []
    for r in on.itertuples():
        lo = pd.Timestamp(r.prev_day).tz_localize("America/New_York") + (pd.Timedelta(hours=13) if r.prev_day in EARLY_CLOSES else pd.Timedelta(hours=16))
        hi = pd.Timestamp(r.day).tz_localize("America/New_York") + pd.Timedelta(hours=9, minutes=30)
        g = s[(s.published_et >= lo) & (s.published_et < hi)]
        g = g[~g.categories.str.split("|").map(lambda l: set(l) <= NOT_NEWS).astype(bool).values]
        cs = sorted(set(c for x in g.categories for c in x.split("|")))
        cats.append("|".join(cs)); nst.append(len(g)); sent.append(int(np.sign(g.sentiment.sum())) if len(g) else 0)
        titles.append(" || ".join(g.title.head(3)))
    on["categories"] = cats; on["n_stories"] = nst; on["net_sentiment"] = sent; on["top_titles"] = titles
    return on


def overnight_summary(on, target):
    out = []
    tags = on.categories.fillna("").str.split("|")
    allc = sorted(set(c for l in tags for c in l if c))
    groups = [("all_nights", pd.Series(True, index=on.index)), ("no_news", on.n_stories == 0), ("any_news", on.n_stories > 0)]
    groups += [(c, tags.map(lambda l, c=c: c in l)) for c in allc]
    for bench in ["ETF", "UNIV"]:
        for k in KS:
            col = f"ab_{bench}_{k}"
            for name, m in groups:
                x = on.loc[m, col].dropna() * 1e4; y = on.loc[~m, col].dropna() * 1e4
                yn = on.loc[on.n_stories == 0, col].dropna() * 1e4
                if len(x) < 5: continue
                tw = stats.ttest_ind(x.abs(), y.abs(), equal_var=False) if len(y) > 2 else None
                tn = stats.ttest_ind(x.abs(), yn.abs(), equal_var=False) if len(yn) > 2 and name != "no_news" else None
                g = on[m & (on.net_sentiment != 0)]
                sv = (g[col] * g.net_sentiment).dropna() * 1e4
                out.append(dict(target=target, bench=bench, k_min=k, group=name, n_nights=len(x), mean_bps=x.mean(),
                                median_bps=x.median(), hit_rate=(x > 0).mean(), t=tstat(x),
                                p=float(2 * stats.t.sf(abs(tstat(x)), len(x) - 1)) if len(x) > 2 and not np.isnan(tstat(x)) else np.nan,
                                mean_abs_bps=x.abs().mean(), mean_abs_other_bps=y.abs().mean() if len(y) else np.nan,
                                abs_ratio_vs_other=x.abs().mean() / y.abs().mean() if len(y) else np.nan,
                                welch_t_abs=tw.statistic if tw else np.nan, p_abs=tw.pvalue if tw else np.nan,
                                mean_abs_nonews_bps=yn.abs().mean() if len(yn) else np.nan,
                                abs_ratio_vs_nonews=x.abs().mean() / yn.abs().mean() if len(yn) else np.nan,
                                p_abs_vs_nonews=tn.pvalue if tn else np.nan,
                                n_signed=len(sv), signed_mean_bps=sv.mean() if len(sv) else np.nan, t_signed=tstat(sv),
                                p_signed=float(2 * stats.t.sf(abs(tstat(sv)), len(sv) - 1)) if len(sv) > 2 and not np.isnan(tstat(sv)) else np.nan))
    return pd.DataFrame(out)


def main(outdir):
    outdir = pathlib.Path(outdir); outdir.mkdir(parents=True, exist_ok=True)
    U = json.loads((DER / "universes_v2.json").read_text())
    need = sorted(set(sum([[t, c["etf"]] + c["extra"] + U[t]["members"] for t, c in TARGETS.items()], [])))
    panel = minute_panel(need)
    r1 = np.log(panel).diff()
    r1[panel.index.strftime("%Y-%m-%d") != pd.Series(panel.index.strftime("%Y-%m-%d")).shift(1).values] = np.nan
    prices = load_prices(); pr = build_lookup(prices)
    evt = pd.read_parquet(DER / "intraday_event_times.parquet"); base = pd.read_parquet(DER / "baseline_times.parquet")
    all_stats, all_on, on_nights, ev_dump = [], [], [], []
    meta = {}
    for t, c in TARGETS.items():
        ck = DER / f"stage_{t}.pkl"            # per-target checkpoint (resumable)
        if ck.exists():
            d = pd.read_pickle(ck)
            all_stats += d["stats"]; all_on.append(d["on_sum"]); on_nights.append(d["nights"]); ev_dump += d["ev"]; meta[t] = d["meta"]
            print(t, "loaded checkpoint", flush=True); continue
        n0s, n0e = len(all_stats), len(ev_dump)
        mem = U[t]["members"]
        ru = r1[mem].mean(axis=1, skipna=True).where(r1[mem].notna().sum(axis=1) >= 6)
        betas = {"etf": daily_betas(r1[t], r1[c["etf"]]), "univ": daily_betas(r1[t], ru)}
        meta[t] = dict(beta_etf_median=float(betas["etf"].median()), beta_univ_median=float(betas["univ"].median()))
        st = pd.read_parquet(DER / f"news_{t}.parquet")
        st["story_key"] = st.source + ":" + st.src_id.astype(str)
        e = evt[evt.target == t].merge(st[["story_key", "source", "categories", "sentiment", "title", "lang", "sec_precision"]],
                                       left_on="story_id", right_on="story_key")
        bpaths = abnormal_paths(pr, t, mem, c["etf"], base, betas)
        base_t = pd.concat([base, bpaths], axis=1)
        for label, sel in [("primary", e.source.isin(["benzinga", "edgar"])), ("benzinga", e.source == "benzinga"),
                           ("edgar", e.source == "edgar"), ("godel_all", e.source == "godel"),
                           ("godel_non_english", (e.source == "godel") & (e.lang != "en"))]:
            es = e[sel]
            if len(es) == 0: continue
            fe = fresh_events(es)
            if label.startswith("godel"):
                fe = fe[fe.category == "all_news"]
            if len(fe) == 0: continue
            fe = fe.reset_index(drop=True)
            paths = abnormal_paths(pr, t, mem, c["etf"], fe, betas)
            fe = pd.concat([fe, paths], axis=1)
            all_stats.append(summarize(fe, base_t, t, label))
            if label == "primary":
                ev_dump.append(fe.assign(target=t))
            if label == "godel_all":   # same calendar window, Benzinga+EDGAR for comparison
                lo, hi = es.day.min(), es.day.max()
                ep = e[e.source.isin(["benzinga", "edgar"]) & (e.day >= lo) & (e.day <= hi)]
                fp = fresh_events(ep); fp = fp[fp.category == "all_news"].reset_index(drop=True)
                fp = pd.concat([fp, abnormal_paths(pr, t, mem, c["etf"], fp, betas)], axis=1)
                all_stats.append(summarize(fp, base_t, t, "primary_in_godel_window"))
        prim = st[st.source.isin(["benzinga", "edgar"])]
        on = overnight(panel, t, c["etf"], mem, betas, prim)
        on_nights.append(on.assign(target=t))
        all_on.append(overnight_summary(on, t))
        meta[t]["n_intraday_story_events"] = int(len(e)); meta[t]["nights"] = int(len(on))
        meta[t]["nights_with_news"] = int((on.n_stories > 0).sum())
        pd.to_pickle(dict(stats=all_stats[n0s:], on_sum=all_on[-1], nights=on_nights[-1], ev=ev_dump[n0e:], meta=meta[t]), str(ck) + ".part")
        import os; os.replace(str(ck) + ".part", ck)
        print(t, meta[t], flush=True)
    S = pd.concat(all_stats, ignore_index=True)
    fam = S["source"] == "primary"
    for col, qc in [("p", "q"), ("p_abs", "q_abs"), ("p_signed", "q_signed")]:
        S[qc] = np.nan
        m = fam & (S.n >= 15)
        S.loc[m, qc] = bh(S.loc[m, col].values)
    S.to_csv(outdir / "intraday_event_stats.csv", index=False, float_format="%.4g")
    O = pd.concat(all_on, ignore_index=True)
    m = O.n_nights >= 10
    for col, qc in [("p", "q"), ("p_abs", "q_abs"), ("p_signed", "q_signed")]:
        O[qc] = np.nan; O.loc[m, qc] = bh(O.loc[m, col].values)
    O.to_csv(outdir / "overnight_stats.csv", index=False, float_format="%.4g")
    pd.concat(on_nights).to_csv(outdir / "overnight_nights.csv.gz", index=False, float_format="%.6g")
    E = pd.concat(ev_dump)
    keep = ["target", "category", "day", "t0_ms", "source", "title", "sentiment"] + [c for c in E.columns if c.startswith(("ar_", "raw_"))]
    E[keep].to_csv(outdir / "intraday_events.csv.gz", index=False, float_format="%.6g")
    (outdir / "run_meta.json").write_text(json.dumps(dict(meta=meta, universes={t: U[t]["members"] for t in U}), indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
