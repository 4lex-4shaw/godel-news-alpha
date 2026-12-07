"""End-to-end study runner. Resumable pieces are cached under data/derived/ (built once per tag);
results go to a NEW folder results/<date>[_HHMM]/ each run (never overwrites earlier results).

python -m src.run_study [--build 20261207]
"""
import argparse, datetime as dt, json, pathlib, sys
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from . import panel as P, universe as U, abnormal as A, event_study as E, overnight as O, episodes as EP, news as N
from .classify import CATEGORIES

ROOT = pathlib.Path(__file__).resolve().parents[1]
DER = ROOT / "data" / "derived"
TARGETS = {
    "TTWO": dict(index="SP500", benches=["SPY"]),
    "LLY":  dict(index="SP500", benches=["SPY"]),
    "ASML": dict(index="NDX100", benches=["QQQ", "EWN"]),
}


def outdir():
    d = ROOT / "results" / dt.date.today().isoformat()
    if d.exists():
        d = ROOT / "results" / (dt.date.today().isoformat() + dt.datetime.now().strftime("_%H%M"))
    d.mkdir(parents=True)
    return d


def fmt(df, cols=None, nd=1):
    df = df.copy()
    for c in df.columns:
        if df[c].dtype.kind == "f":
            df[c] = df[c].map(lambda v: "" if pd.isna(v) else (f"{v:.0%}" if c in ("hit_rate",) else f"{v:.{2 if c.startswith('t_') or 'ratio' in c or c.startswith('welch') else nd}f}"))
    return df.to_markdown(index=False)


def add_q(df, tcols, ncols, min_n=8):
    """Two-sided p from Student t (df = n-1) and Benjamini-Hochberg q across all rows with n >= min_n,
    separately per statistic. Rows below min_n get NaN."""
    from scipy import stats
    df = df.copy()
    for tc, nc in zip(tcols, ncols):
        ok = df[tc].notna() & (df[nc] >= min_n)
        p = pd.Series(np.nan, index=df.index)
        p[ok] = 2 * stats.t.sf(df.loc[ok, tc].abs(), df.loc[ok, nc] - 1)
        q = pd.Series(np.nan, index=df.index)
        if ok.sum():
            ps = p[ok].sort_values(); m = len(ps)
            qs = (ps * m / np.arange(1, m + 1))[::-1].cummin()[::-1].clip(upper=1)
            q[qs.index] = qs
        df["q_" + tc] = q
    return df


def coverage_start(st, min_week=20):
    """First Monday of the first week with >= min_week stories; Godel is sparse before that."""
    w = st["published_et"].dt.tz_localize(None).dt.to_period("W").value_counts().sort_index()
    first = w[w >= min_week].index[0]
    return pd.Timestamp(first.start_time).normalize()


def split_check(panel, tickers, ses_max, ses_min):
    flags = []
    days = list(ses_min.index)
    for i in range(1, len(days)):
        pc = panel.loc[ses_max[days[i - 1]], tickers]; op = panel.loc[ses_min[days[i]] + pd.Timedelta(minutes=4), tickers]
        r = np.log(op / pc)
        for tk, v in r.items():
            if pd.notna(v) and abs(v) > 0.25:
                flags.append(dict(ticker=tk, day=str(days[i].date()), overnight_logret=round(float(v), 3)))
    return flags


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--build", default=dt.date.today().strftime("%Y%m%d"))
    a = ap.parse_args()
    b = a.build
    for t in TARGETS:
        if not (DER / f"news_{t}_{b}.parquet").exists():
            N.main(b); break
    panel = P.build(b)
    panel.index = panel.index.tz_localize(None)
    rets = P.returns(panel)
    smin, smax = P.session_bounds(panel)
    out = outdir()
    log = []
    def say(m):
        print(m, flush=True); log.append(m)
    say(f"panel {panel.shape}, {panel.index.min()} .. {panel.index.max()}, results -> {out.relative_to(ROOT)}")
    meta = json.loads((DER / f"news_meta_{b}.json").read_text())
    universes, summary_md, all_intra, all_on, all_ep = {}, [], [], [], []
    for tk, cfg in TARGETS.items():
        st = pd.read_parquet(DER / f"news_{tk}_{b}.parquet")
        uni = U.pick(rets, tk, cfg["index"])
        universes[tk] = uni
        say(f"{tk}: universe {uni['members']} (overlap with early window {uni['overlap_with_early']}/10)")
        bench_series = {e: rets[e] for e in cfg["benches"]}
        bench_series["UNIVERSE_EW"] = rets[uni["members"]].mean(axis=1, skipna=True)
        cov_start = coverage_start(st)
        st_all = st
        st = st[st["published_et"].dt.tz_localize(None) >= cov_start - pd.Timedelta(days=4)]   # keep news of the first night
        say(f"{tk}: dense news coverage from {cov_start.date()} ({len(st_all)} stories total, {int((st_all['published_et'].dt.tz_localize(None) >= cov_start).sum())} in window)")
        cov_mask = rets.index >= cov_start
        events = E.make_events(st, smin, smax)
        events = events[events["t0"] >= cov_start].reset_index(drop=True)
        on = O.overnight_returns(panel, [tk] + cfg["benches"] + uni["members"], smin, smax)
        on[f"UNIVERSE_EW__5"] = on[[f"{m}__5" for m in uni["members"]]].mean(axis=1)
        on[f"UNIVERSE_EW__15"] = on[[f"{m}__15" for m in uni["members"]]].mean(axis=1)
        on = on[on["day"] >= cov_start].reset_index(drop=True)
        on = O.tag_nights(on, st)
        for bn, rb in bench_series.items():
            ar, betas = A.abnormal(rets[tk], rb)
            cars, paths = E.car_table(ar, events, smax)
            base = E.baseline_abs(ar, cov_mask)
            sm = E.summarize(cars, base)
            sm.insert(0, "benchmark", bn); sm.insert(0, "target", tk)
            all_intra.append(sm)
            cars.assign(target=tk, benchmark=bn).to_parquet(DER / f"cars_{tk}_{bn}_{out.name}.parquet")
            # path chart data
            pth = paths.copy(); pth["category"] = cars["category"].values
            mp = pth.groupby("category").mean() * 1e4
            cnt = cars.groupby("category").size()
            top = [c for c in cnt.sort_values(ascending=False).index if c != "all_news"][:6] + ["all_news"]
            fig, ax = plt.subplots(figsize=(8, 4.5))
            for c in top:
                if c in mp.index:
                    ax.plot(mp.columns.astype(int), mp.loc[c].values, label=f"{c} (n={cnt[c]})", lw=2 if c == "all_news" else 1.2)
            ax.axvline(0, color="k", lw=.8); ax.axhline(0, color="grey", lw=.5)
            ax.set_title(f"{tk} vs {bn}: mean cumulative abnormal return around story minute (bps)")
            ax.set_xlabel("minutes from story (t0 = story minute)"); ax.set_ylabel("bps"); ax.legend(fontsize=7)
            fig.tight_layout(); fig.savefig(out / f"car_path_{tk}_{bn}.png", dpi=110); plt.close(fig)
            # episodes
            ep, roll = EP.find(ar.loc[cov_mask])
            ep, base_rate, cat_base = EP.match(ep, st, roll)
            ep.insert(0, "benchmark", bn); ep.insert(0, "target", tk)
            all_ep.append(dict(target=tk, benchmark=bn, episodes=ep, base_rate=base_rate, cat_base=cat_base))
            # overnight
            for k in O.KS:
                bcol = f"{bn}__{k}"
                bet = on["day"].map(betas).fillna(1.0)
                on[f"abn_{bn}_{k}"] = on[f"{tk}__{k}"] - bet * on[bcol]
                s2 = O.summarize(on, f"abn_{bn}_{k}", [c for c in CATEGORIES if c != "other"] + ["other"])
                s2.insert(0, "window", f"prev_close->09:{30 + k}"); s2.insert(0, "benchmark", bn); s2.insert(0, "target", tk)
                all_on.append(s2)
        for k in O.KS:
            on[f"raw_{k}"] = on[f"{tk}__{k}"]
        on.drop(columns=[c for c in on.columns if "__" in c and not c.startswith(tk + "__")]).to_csv(out / f"overnight_nights_{tk}.csv", index=False)
    intra = add_q(pd.concat(all_intra, ignore_index=True), ["t_stat", "t_abs", "t_signed"], ["n", "n", "n_signed"])
    intra.to_csv(out / "intraday_event_stats.csv", index=False)
    onx = add_q(pd.concat(all_on, ignore_index=True), ["t_stat", "welch_t_abs", "t_signed"], ["n_nights", "n_nights", "n_signed"])
    onx.to_csv(out / "overnight_stats.csv", index=False)
    (out / "universes.json").write_text(json.dumps(universes, indent=1))
    epi_rows, epi_cat = [], []
    for e in all_ep:
        ep = e["episodes"]
        if len(ep):
            ep.to_csv(out / f"episodes_{e['target']}_{e['benchmark']}.csv", index=False)
        n = len(ep); m = int((ep["n_news"] > 0).sum()) if n else 0
        up = ep[ep["car_bps"] > 0] if n else ep; dn = ep[ep["car_bps"] < 0] if n else ep
        epi_rows.append(dict(target=e["target"], benchmark=e["benchmark"], episodes=n, up=len(up), down=len(dn),
                             with_news=m, share_with_news=m / n if n else np.nan, base_rate=e["base_rate"],
                             lift=(m / n) / e["base_rate"] if n and e["base_rate"] else np.nan))
        if n:
            for c, br in e["cat_base"].items():
                k = int(ep["categories"].str.split("|").map(lambda l: c in l).sum())
                if k:
                    epi_cat.append(dict(target=e["target"], benchmark=e["benchmark"], category=c, episodes_with_cat=k,
                                        share=k / n, base_rate=br, lift=(k / n) / br if br else np.nan))
    epi = pd.DataFrame(epi_rows); epi.to_csv(out / "episodes_summary.csv", index=False)
    epic = pd.DataFrame(epi_cat).sort_values(["target", "benchmark", "lift"], ascending=[True, True, False])
    epic.to_csv(out / "episodes_by_category.csv", index=False)
    # split check
    allt = sorted(set(sum([[t] + c["benches"] + universes[t]["members"] for t, c in TARGETS.items()], [])))
    flags = split_check(panel, allt, smax, smin)
    (out / "split_check.json").write_text(json.dumps(flags, indent=1))
    # overnight chart
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    for ax, tk in zip(axes, TARGETS):
        bn = TARGETS[tk]["benches"][0]
        g = onx[(onx.target == tk) & (onx.benchmark == bn) & (onx.window == "prev_close->09:35") & (onx.n_nights >= 3)]
        g = g.assign(lab=g["group"] + " (n=" + g["n_nights"].astype(str) + ")").set_index("lab")["mean_abs_bps"].sort_values()
        ax.barh(g.index, g.values, color=["tab:grey" if i.startswith(("no_news", "all_nights")) else "tab:blue" for i in g.index])
        ax.set_title(f"{tk}: mean |abnormal| prev close->09:35 vs {bn} (bps)", fontsize=9)
    fig.tight_layout(); fig.savefig(out / "overnight_abs_by_category.png", dpi=110); plt.close(fig)
    # markdown summary
    md = [f"# Results {out.name}", "", f"Price panel: {panel.index.min()} to {panel.index.max()} ET, {panel.shape[1]} tickers. News build {b}.", ""]
    md += ["## Universes (top-10 1-minute return correlation, last 60 trading days)", ""]
    for tk, u in universes.items():
        md.append(f"* **{tk}** ({u['index']}, {u['window'][0]}..{u['window'][1]}): " +
                  ", ".join(f"{m} {u['corr'][m]:.2f}" for m in u["members"]) +
                  f". Overlap with first-60-day universe ({u['early_window'][0]}..{u['early_window'][1]}): {u['overlap_with_early']}/10.")
    md += ["", "## News kept per target", ""]
    for m in meta:
        md.append(f"* {m['ticker']}: {m['docs_relevant_all_langs']} relevant docs (all languages), {m['docs_kept_langs']} in en/zh/home language, {m['stories']} deduped stories. Languages (all relevant): {m['langs_all']}")
    md += ["", "## Intraday: post-story CAR by category (events during regular session; n >= 5)", ""]
    for h in [5, 15, 60]:
        md += [f"### Horizon {h} min", ""]
        g = intra[(intra.horizon == h) & (intra.n >= 5)][["target", "benchmark", "category", "n", "n_days", "mean_bps", "median_bps", "hit_rate", "t_stat", "mean_abs_bps", "abs_ratio", "t_abs", "n_signed", "signed_mean_bps", "t_signed", "q_t_stat", "q_t_abs", "q_t_signed"]]
        md += [fmt(g), ""]
    md += ["## Intraday episodes (|z| >= 3 on 15-min CAR) matched to news", "", fmt(epi), "",
           "### Categories over-represented in episodes (lift = share of episodes with category / share of all 15-min windows with category; episodes_with_cat >= 3)", "",
           fmt(epic[epic.episodes_with_cat >= 3]), ""]
    md += ["## Overnight: prior close -> 09:35 / 09:45 abnormal return by overnight news category (n_nights >= 3)", ""]
    md += [fmt(onx[onx.n_nights >= 3]), ""]
    md += ["## Largest overnight abnormal moves (prev close -> 09:35 vs primary ETF) and the overnight stories", ""]
    for tk, cfg in TARGETS.items():
        nn = pd.read_csv(out / f"overnight_nights_{tk}.csv")
        col = f"abn_{cfg['benches'][0]}_5"
        nn = nn.reindex(nn[col].abs().sort_values(ascending=False).index).head(8)
        md += [f"**{tk}**", "", "| day | abn bps | uni-abn bps | stories | categories | top titles |", "|---|---|---|---|---|---|"]
        for r in nn.itertuples():
            md.append(f"| {str(r.day)[:10]} | {getattr(r, col) * 1e4:.0f} | {r.abn_UNIVERSE_EW_5 * 1e4:.0f} | {r.n_stories} | {r.categories if isinstance(r.categories, str) else ''} | {(r.top_titles if isinstance(r.top_titles, str) else '')[:220].replace('|', '/')} |")
        md.append("")
    md += ["## Largest intraday episodes vs universe (15-min CAR) and matched stories", ""]
    for e in all_ep:
        if e["benchmark"] != "UNIVERSE_EW" or not len(e["episodes"]):
            continue
        ep = e["episodes"].reindex(e["episodes"]["z"].abs().sort_values(ascending=False).index).head(8)
        md += [f"**{e['target']}**", "", "| window end (ET) | CAR bps | z | n stories | categories | top title |", "|---|---|---|---|---|---|"]
        for r in ep.itertuples():
            md.append(f"| {r.end} | {r.car_bps:.0f} | {r.z:.1f} | {r.n_news} | {r.categories} | {str(r.top_title)[:160].replace('|', '/')} |")
        md.append("")
    md += ["## Split / gap check (|overnight log return| > 25% among targets, benchmarks, universes)", "", json.dumps(flags), ""]
    md += ["## Run log", ""] + [f"* {l}" for l in log]
    (out / "summary.md").write_text("\n".join(md))
    say(f"done -> {out}")


if __name__ == "__main__":
    main()
