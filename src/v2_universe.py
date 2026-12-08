"""v2 universe: 10 index members with the highest correlation of regular-session 1-minute log returns
with the target over the WHOLE study window 2021-12-09..2026-12-07 (first minute of each day dropped,
>= 80% non-missing minute returns, one share class per company, old symbols mapped to current).
Also per-calendar-year top-10 for stability. Streaming sufficient statistics (memory-light)."""
import json, sys
import numpy as np, pandas as pd
from .v2_common import ROOT, DER, TARGETS, days, day_close_panel
from .universe import members

PAIRS = {"GOOGL": "GOOG", "FOXA": "FOX", "NWSA": "NWS"}   # drop the second line, keep one per company


def main():
    DER.mkdir(parents=True, exist_ok=True)
    cands = {t: [m for m in members(c["index"]) if m != t and m not in PAIRS] for t, c in TARGETS.items()}
    allt = sorted(set(sum(cands.values(), [])) | set(TARGETS))
    stats = {}   # (target, year) -> dict of arrays
    nmin = {}
    for i, d in enumerate(days()):
        w = day_close_panel(d, allt)
        r = np.log(w).diff().iloc[1:]        # drops first minute
        y = d[:4]
        for t in TARGETS:
            if t not in r.columns: continue
            c = [x for x in cands[t] if x in r.columns]
            X = r[c].to_numpy(); Y = r[t].to_numpy()[:, None]
            m = ~np.isnan(X) & ~np.isnan(Y)
            Xz = np.where(m, X, 0); Yz = np.where(m, Y, 0)
            for key in [(t, y), (t, "all")]:
                s = stats.setdefault(key, {})
                for k, v in dict(n=m.sum(0), sx=Xz.sum(0), sy=Yz.sum(0), sxx=(Xz**2).sum(0), syy=(Yz**2).sum(0), sxy=(Xz*Yz).sum(0)).items():
                    s.setdefault(k, {}); 
                    for j, cc in enumerate(c):
                        s[k][cc] = s[k].get(cc, 0.0) + float(v[j])
            nmin[(t, y)] = nmin.get((t, y), 0) + len(r); nmin[(t, "all")] = nmin.get((t, "all"), 0) + len(r)
        if i % 100 == 0: print(d, flush=True)
    out = {}
    for (t, y), s in stats.items():
        n = pd.Series(s["n"]); sx = pd.Series(s["sx"]); sy = pd.Series(s["sy"])
        cov = pd.Series(s["sxy"]) / n - sx / n * sy / n
        vx = pd.Series(s["sxx"]) / n - (sx / n) ** 2; vy = pd.Series(s["syy"]) / n - (sy / n) ** 2
        corr = (cov / np.sqrt(vx * vy))[n >= 0.8 * nmin[(t, y)]].sort_values(ascending=False)
        out.setdefault(t, {})[y] = {k: round(float(v), 4) for k, v in corr.head(25).items()}
    res = {}
    for t in TARGETS:
        top = list(out[t]["all"])[:10]
        yrs = {y: list(v)[:10] for y, v in out[t].items() if y != "all"}
        res[t] = dict(index=TARGETS[t]["index"], members=top, corr={k: out[t]["all"][k] for k in top},
                      top25_full_window=out[t]["all"], top10_by_year=yrs,
                      overlap_by_year={y: len(set(v) & set(top)) for y, v in yrs.items()})
    (DER / "universes_v2.json").write_text(json.dumps(res, indent=1))
    for t, v in res.items(): print(t, v["members"], v["overlap_by_year"])


if __name__ == "__main__":
    main()
