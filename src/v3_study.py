"""Intraday deep dive (v3), step 3: abnormal returns at 1s..60m from first-release time, matched no-news baseline,
size / direction / tone tests with BH-FDR, pre-story drift (Benzinga time vs first release), tradability.
Prices: last regular-session 1-second close before t (PC mirror D:\\massive-seconds for 23 tickers, Massive REST on
the box for the rest); if no 1-second trade exists yet in the session, fall back to the last completed SIP minute
bar close. Betas: v2 prior-20-day 5-minute OLS vs the index ETF and vs the equal-weight 10-stock universe.
Per-target checkpoints: data/derived/v3/ar_<T>.parquet.
"""
import json, sys, os, pathlib
import numpy as np, pandas as pd
from .v2_common import ROOT, TARGETS
from .v2_study import sample_box, daily_betas, clustered, bh, tstat
from .v3_retime import DER

POST = [1, 5, 10, 30, 60, 300, 900, 1800, 3600]
HL = {1: "1s", 5: "5s", 10: "10s", 30: "30s", 60: "1m", 300: "5m", 900: "15m", 1800: "30m", 3600: "60m"}
PRE = [(-300, 0, "pre5m"), (-60, 0, "pre1m")]
ENTRY = [1, 5, 10, 30, 60]; EXIT = [300, 900, 3600]
COST_RT = {"TTWO": 2.0, "LLY": 3.0, "ASML": 5.0}     # rough round-trip spread cost, bps (stress = 2x)


def prices():
    ck = DER / "prices.parquet"
    if ck.exists(): return pd.read_parquet(ck)
    q = pd.read_parquet(DER / "queries_all.parquet")
    pc = pd.read_csv(DER / "samples_pc.csv.gz", dtype={"ticker": str, "date": str})
    pc = pc[~((pc.ticker == "XYZ") & (pc.date <= "2025-01-20"))]
    rq = q[~q.ticker.isin(set(pc.ticker)) | ((q.ticker == "XYZ") & (q.date <= "2025-01-20"))]
    p = pd.concat([pc[["ticker", "date", "ms", "price"]], sample_box(rq)], ignore_index=True)
    p = p.merge(q, on=["ticker", "date", "ms"], how="right")
    # minute fallback
    mp = pd.read_parquet(ROOT / "data/derived/v2/minute_panel.parquet")
    miss = p.price.isna()
    ts = pd.to_datetime(p.loc[miss, "ms"], unit="ms", utc=True).dt.tz_convert("America/New_York").dt.floor("min") - pd.Timedelta(minutes=1)
    st = mp.stack(); st.index.names = ["ts", "ticker"]
    fb = st.reindex(pd.MultiIndex.from_arrays([pd.DatetimeIndex(ts), p.loc[miss, "ticker"].values])).values
    ok_open = (p.loc[miss, "ms"].values - p.loc[miss, "open_ms"].values) >= 60000
    p["src"] = "1s"
    p.loc[miss, "price"] = np.where(ok_open, fb, np.nan)
    p.loc[miss, "src"] = np.where(ok_open & ~np.isnan(fb), "1m_fallback", "missing")
    p.to_parquet(ck, index=False)
    return p


def betas_for(t, mem, etf):
    mp = pd.read_parquet(ROOT / "data/derived/v2/minute_panel.parquet")
    r1 = np.log(mp).diff(); d = mp.index.strftime("%Y-%m-%d")
    r1[d != pd.Series(d).shift(1).values] = np.nan
    ru = r1[mem].mean(axis=1).where(r1[mem].notna().sum(axis=1) >= 6)
    return {"ETF": daily_betas(r1[t], r1[etf]), "UNIV": daily_betas(r1[t], ru)}


def compute_ar(pr, t, mem, etf, times, betas, end_ms):
    """times: array of ms; returns dict of window -> (raw, ar_ETF, ar_UNIV)."""
    def P(tk, ms):
        return pr.reindex(pd.MultiIndex.from_arrays([np.repeat(tk, len(ms)), ms])).to_numpy()
    out = {}
    wins = [(0, h, HL[h]) for h in POST] + PRE + [(n, h, f"tr{n}s_{HL[h]}") for n in ENTRY for h in EXIT]
    cache = {}
    def get(tk, off):
        k = (tk, off)
        if k not in cache: cache[k] = P(tk, times + off * 1000)
        return cache[k]
    for o1, o2, lab in wins:
        valid = times + o2 * 1000 <= end_ms
        rt = np.log(get(t, o2) / get(t, o1)); re_ = np.log(get(etf, o2) / get(etf, o1))
        rm = np.vstack([np.log(get(m, o2) / get(m, o1)) for m in mem]); cnt = (~np.isnan(rm)).sum(0)
        with np.errstate(all="ignore"):
            ru = np.where(cnt >= 6, np.nansum(rm, 0) / np.maximum(cnt, 1), np.nan)
        out[f"raw_{lab}"] = np.where(valid, rt, np.nan)
        out[f"ETF_{lab}"] = np.where(valid, rt - betas["ETF"] * re_, np.nan)
        out[f"UNIV_{lab}"] = np.where(valid, rt - betas["UNIV"] * ru, np.nan)
    return pd.DataFrame(out)


def run_target(t, pr, U):
    ck = DER / f"ar_{t}.parquet"; ckp = DER / f"arp_{t}.parquet"
    if ck.exists() and ckp.exists(): return pd.read_parquet(ck), pd.read_parquet(ckp)
    from .v3_events import session
    mem = U[t]["members"]; etf = TARGETS[t]["etf"]; b = betas_for(t, mem, etf)
    E = pd.read_parquet(DER / "events.parquet"); E = E[E.target == t].reset_index(drop=True)
    P = pd.read_parquet(DER / "pseudo.parquet"); P = P[P.target == t].reset_index(drop=True)
    endms = lambda days: np.array([int(session(d)[1].timestamp() * 1000) for d in days])
    def bet(days):
        return {k: days.map(v).fillna(1.0).to_numpy() for k, v in b.items()}
    a = compute_ar(pr, t, mem, etf, E.eff_ms.to_numpy(), bet(E.day), endms(E.day))
    bzm = np.where(E.bz_ms > 0, E.bz_ms, E.eff_ms)
    ab = compute_ar(pr, t, mem, etf, bzm, bet(E.day), endms(E.day)).add_prefix("bz_")
    E = pd.concat([E, a, ab], axis=1)
    ap = compute_ar(pr, t, mem, etf, P.p_ms.to_numpy(), bet(P.day), endms(P.day))
    P = pd.concat([P, ap], axis=1)
    E.to_parquet(str(ck) + ".part"); os.replace(str(ck) + ".part", ck)
    P.to_parquet(str(ckp) + ".part"); os.replace(str(ckp) + ".part", ckp)
    return E, P


def stats_cells(E, P, t, window="main", prefix=""):
    rows = []
    pabs = P.groupby("eff_ms")
    labs = [HL[h] for h in POST] + ["pre5m", "pre1m"]
    E = E[E.window == window].copy()
    E["tone_lab"] = E.tone.map({1: "tone+", -1: "tone-", 0: "tone0"})
    groups = [(c, g) for c, g in E.groupby("category")]
    groups += [(f"{c}|{tl}", g2) for c, g in E.groupby("category") for tl, g2 in g.groupby("tone_lab")]
    for bench in ["ETF", "UNIV"]:
        for lab in labs:
            col = f"{bench}_{lab}"
            pm = pabs[col].apply(lambda x: x.abs().mean()).rename("pabs")
            for cat, g in groups:
                x = g[[col, "eff_ms", "day", "tone"]].dropna(subset=[col]).merge(pm, left_on="eff_ms", right_index=True, how="left")
                if len(x) < 5: continue
                v = x[col] * 1e4
                tc, pc = clustered(v.values, x.day.values)
                xs = x.dropna(subset=["pabs"])
                dsz = (xs[col].abs() - xs.pabs) * 1e4
                ts_, ps_ = clustered(dsz.values, xs.day.values)
                sg = x[x.tone != 0]; sv = sg[col] * sg.tone * 1e4
                tg, pg = clustered(sv.values, sg.day.values) if len(sv) >= 5 else (np.nan, np.nan)
                rows.append(dict(target=t, bench=bench, category=cat, horizon=lab, n=len(v), n_days=x.day.nunique(),
                                 mean_bps=v.mean(), median_bps=v.median(), hit=(v > 0).mean(), t_dir=tc, p_dir=pc,
                                 mean_abs_bps=(xs[col].abs() * 1e4).mean(), base_abs_bps=xs.pabs.mean() * 1e4,
                                 size_ratio=xs[col].abs().mean() / xs.pabs.mean() if len(xs) else np.nan,
                                 t_size=ts_, p_size=ps_, n_toned=len(sv), signed_bps=sv.mean() if len(sv) else np.nan,
                                 t_signed=tg, p_signed=pg))
    return pd.DataFrame(rows)


def predrift(E, P):
    """Retimed events: pre-window |AR| and tone-signed AR at Benzinga time vs first-release time, vs matched baseline."""
    out = []
    pm = P.groupby("eff_ms")
    for t, g0 in E[(E.window == "main") & (E.category == "all_news")].groupby("target"):
        for kind in ["retimed", "benzinga_time", "edgar_only"]:
            g = g0[g0.kind == kind]
            if len(g) < 3: continue
            for bench in ["ETF", "UNIV"]:
                for lab in ["pre5m", "pre1m", "1m", "5m"]:
                    col = f"{bench}_{lab}"
                    base = pm[col].apply(lambda x: x.abs().mean())
                    bb = g.eff_ms.map(base)
                    r = dict(target=t, kind=kind, bench=bench, window=lab, n=int(g[col].notna().sum()),
                             abs_first_bps=g[col].abs().mean() * 1e4, base_abs_bps=bb.mean() * 1e4,
                             ratio_first=g[col].abs().mean() / bb.mean())
                    if kind == "retimed":
                        r.update(abs_bz_bps=g[f"bz_{col}"].abs().mean() * 1e4, ratio_bz=g[f"bz_{col}"].abs().mean() / bb.mean())
                        tn = g[g.tone != 0]
                        r.update(signed_first_bps=(tn[col] * tn.tone).mean() * 1e4, signed_bz_bps=(tn[f"bz_{col}"] * tn.tone).mean() * 1e4, n_toned=len(tn))
                    out.append(r)
    return pd.DataFrame(out)


def tradability(E):
    rows = []
    e = E[(E.window == "main") & (E.tone != 0)]
    for (t, cat), g in e.groupby(["target", "category"]):
        cost = COST_RT[t]
        for clock in ["first", "bz"]:
            gg = g if clock == "first" else g[g.kind == "retimed"]
            pre = "" if clock == "first" else "bz_"
            for n in ENTRY:
                for h in EXIT:
                    for leg, hedge_cost in [("raw", 0.0), ("ETF", 0.5)]:
                        col = f"{pre}{leg}_tr{n}s_{HL[h]}"
                        x = gg[[col, "tone", "day"]].dropna()
                        if len(x) < 10: continue
                        gross = x[col] * x.tone * 1e4
                        net = gross - cost - hedge_cost
                        tt, pp = clustered(net.values, x.day.values)
                        rows.append(dict(target=t, category=cat, clock=clock, entry_s=n, exit=HL[h], leg=leg, n=len(x),
                                         gross_bps=gross.mean(), cost_bps=cost + hedge_cost, net_bps=net.mean(),
                                         net_stress_bps=(gross - 2 * (cost + hedge_cost)).mean(), hit_net=(net > 0).mean(),
                                         t_net=tt, p_net=pp))
    return pd.DataFrame(rows)


def main(outdir):
    out = pathlib.Path(outdir); out.mkdir(parents=True, exist_ok=True)
    U = json.loads((ROOT / "data/derived/v2/universes_v2.json").read_text())
    pr0 = prices()
    srcshare = pr0.src.value_counts(normalize=True).round(4).to_dict()
    pr = pr0.set_index(["ticker", "ms"])["price"]; pr = pr[~pr.index.duplicated()]
    Es, Ps, S = [], [], []
    for t in TARGETS:
        E, P = run_target(t, pr, U); Es.append(E); Ps.append(P)
        for w in ["main", "edge"]:
            s = stats_cells(E, P, t, w); s["window"] = w; S.append(s)
        print(t, "done", flush=True)
    S = pd.concat(S, ignore_index=True)
    fam = (S.window == "main") & (S.n >= 15) & ~S.horizon.str.startswith("pre")
    for p, q in [("p_dir", "q_dir"), ("p_size", "q_size"), ("p_signed", "q_signed")]:
        S[q] = np.nan; S.loc[fam, q] = bh(S.loc[fam, p].values)
    S.to_csv(out / "intraday_v3_stats.csv", index=False, float_format="%.4g")
    E = pd.concat(Es, ignore_index=True); P = pd.concat(Ps, ignore_index=True)
    D = predrift(E, P); D.to_csv(out / "intraday_v3_predrift.csv", index=False, float_format="%.4g")
    T = tradability(E)
    T["q_net"] = np.nan; m = T.n >= 15; T.loc[m, "q_net"] = bh(T.loc[m, "p_net"].values)
    T.to_csv(out / "intraday_v3_tradability.csv", index=False, float_format="%.4g")
    keep = ["target", "category", "window", "kind", "day", "eff_ms", "bz_ms", "lag_s", "retime_src", "tone", "title"] + \
           [c for c in E.columns if c.startswith(("UNIV_", "ETF_", "raw_")) and "tr" not in c]
    E[keep].to_csv(out / "intraday_v3_events.csv.gz", index=False, float_format="%.6g")
    (out / "intraday_v3_meta.json").write_text(json.dumps(dict(price_source_share=srcshare), indent=1))
    print("price sources", srcshare)


if __name__ == "__main__":
    main(sys.argv[1])
