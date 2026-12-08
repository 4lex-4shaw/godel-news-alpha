"""Summaries + charts for study v2 -> results/<date>/ (summary tables written as markdown fragments)."""
import sys, json, pathlib
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

HORD = ["10s", "30s", "1m", "5m", "15m", "30m", "60m"]


def fmt(x, d=1):
    return "" if pd.isna(x) else f"{x:.{d}f}"


def top_intraday(S, t, k=8):
    s = S[(S.target == t) & (S.source == "primary") & (S.n >= 15)].copy()
    s["qmin"] = s[["q", "q_abs", "q_signed"]].min(axis=1)
    return s.sort_values(["qmin", "p"]).head(k)


def path_table(S, t, cats, bench):
    s = S[(S.target == t) & (S.source == "primary") & (S.bench == bench) & S.category.isin(cats)]
    pv = s.pivot_table(index="category", columns="horizon", values="mean_bps").reindex(columns=HORD)
    n = s.groupby("category").n.max()
    pv.insert(0, "n", n)
    return pv


def chart(S, out, t):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2), sharey=False)
    s = S[(S.target == t) & (S.source == "primary") & (S.n >= 30)]
    hs = [10, 30, 60, 300, 900, 1800, 3600]
    for ax, b in zip(axes, ["ETF", "UNIV"]):
        x = s[s.bench == b]
        sig = x.groupby("category").p.min().sort_values().head(7).index
        for c in sig:
            y = x[x.category == c].set_index("h_s").reindex(hs)["mean_bps"]
            ax.plot(np.log10(hs), y.values, marker="o", label=f"{c} (n={int(x[x.category==c].n.max())})")
        ax.axhline(0, color="k", lw=.5); ax.set_xticks(np.log10(hs)); ax.set_xticklabels(HORD)
        ax.set_title(f"{t}: mean abnormal return after story vs {'index ETF' if b=='ETF' else 'peer universe'}")
        ax.set_ylabel("bps"); ax.legend(fontsize=7)
    fig.tight_layout(); fig.savefig(out / f"car_by_horizon_{t}.png", dpi=110); plt.close(fig)


def main(outdir):
    out = pathlib.Path(outdir)
    S = pd.read_csv(out / "intraday_event_stats.csv"); O = pd.read_csv(out / "overnight_stats.csv")
    for t in ["TTWO", "LLY", "ASML"]:
        chart(S, out, t)
    # compact tables for the summary
    lines = []
    for t in ["TTWO", "LLY", "ASML"]:
        lines.append(f"\n### {t}: strongest intraday cells (primary = Benzinga + EDGAR, n >= 15, sorted by min BH q)\n")
        lines.append("| bench | category | horizon | n (days) | mean bps | median | hit | t(day) | p | q | abs ratio | q_abs | signed bps (n) | q_signed |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in top_intraday(S, t, 12).itertuples():
            lines.append(f"| {r.bench} | {r.category} | {r.horizon} | {r.n} ({r.n_days}) | {fmt(r.mean_bps)} | {fmt(r.median_bps)} | {fmt(r.hit_rate,2)} | {fmt(r.t_day,2)} | {fmt(r.p,3)} | {fmt(r.q,3)} | {fmt(r.abs_ratio,2)} | {fmt(r.q_abs,3)} | {fmt(r.signed_mean_bps)} ({r.n_signed}) | {fmt(r.q_signed,3)} |")
        o = O[(O.target == t) & (O.n_nights >= 10)].copy()
        o["qmin"] = o[["q", "q_abs", "q_signed"]].min(axis=1)
        lines.append(f"\n### {t}: overnight (prior close -> first k minutes), strongest groups\n")
        lines.append("| bench | k | group | nights | mean bps | t | q | mean abs | abs vs other nights | q_abs | abs vs no-news nights | signed bps (n) | q_signed |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in o.sort_values(["qmin", "p_abs"]).head(12).itertuples():
            lines.append(f"| {r.bench} | {r.k_min} | {r.group} | {r.n_nights} | {fmt(r.mean_bps)} | {fmt(r.t,2)} | {fmt(r.q,3)} | {fmt(r.mean_abs_bps)} | {fmt(r.abs_ratio_vs_other,2)} | {fmt(r.q_abs,3)} | {fmt(r.abs_ratio_vs_nonews,2)} | {fmt(r.signed_mean_bps)} ({r.n_signed}) | {fmt(r.q_signed,3)} |")
    (out / "tables.md").write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main(sys.argv[1])
