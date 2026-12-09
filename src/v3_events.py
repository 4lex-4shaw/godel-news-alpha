"""Intraday deep dive (v3), step 2: intraday events, matched no-news pseudo-events, 1-second price queries.

* Retime classes: 'retimed' = matched first release 0 < lag <= 30 min before Benzinga; 'followup' = matched
  release > 30 min earlier (story is commentary on already-public news; effective time = the release).
* Effective time inside regular hours only: main window 09:35:00 <= t < 15:55:00 ET; 'edge' = first/last 5 minutes
  (kept, flagged, reported separately). Half days close 13:00.
* News type (one label, priority order): earnings_guidance > m_and_a > fda_regulatory > legal > china_export >
  analyst_rating > product > other.  Machine-written items (auto_filler, options_activity, short_interest) dropped.
* Tone: v1 headline lexicon (+1/0/-1).
* Freshness: no earlier event of the same type within 60 min (all_news: 30 min); stories sharing one effective
  time collapse to one event.
* Matched baseline: for each event, 5 pseudo-times at the same time of day on other sessions within +-20 sessions,
  with no target story/filing/wire item within +-60 min.
Offsets (s) queried from each time: -300,-60,0,1,5,10,30,60,300,900,1800,3600.
"""
import json, gzip
import numpy as np, pandas as pd
from .v2_common import ROOT, TARGETS, days, EARLY_CLOSES
from .v3_retime import DER, wires

OFFS = [-300, -60, 0, 1, 5, 10, 30, 60, 300, 900, 1800, 3600]
PC_TICKERS = set(("TTWO ASML LLY APP RDDT UBER NFLX XYZ DASH GOOG AMZN MSFT META MRK JNJ ABBV PFE AMGN BMY GILD VTRS "
                  "VRTX INCY LRCX AMAT KLAC TER MU MRVL AMD INTC AVGO MCHP").split())
DROP = {"auto_filler", "options_activity", "short_interest"}
PRIO = [("earnings_guidance", {"earnings_guidance"}), ("m_and_a", {"m_and_a"}),
        ("fda_regulatory", {"regulatory_approval", "drug_pricing_policy"}), ("legal", {"legal", "patent_ip"}),
        ("china_export", {"china_related", "export_controls_china"}), ("analyst_rating", {"analyst_rating"}),
        ("product", {"product_launch", "sales_reception", "franchise_buzz", "clinical_trial"})]
ET = "America/New_York"


def ntype(cats):
    c = set(cats.split("|"))
    if c <= DROP: return None
    for name, s in PRIO:
        if c & s: return name
    return "other"


def session(day):
    b = pd.Timestamp(day).tz_localize(ET)
    return b + pd.Timedelta(hours=9, minutes=30), b + (pd.Timedelta(hours=13) if day in EARLY_CLOSES else pd.Timedelta(hours=16))


def main():
    U = json.loads((ROOT / "data/derived/v2/universes_v2.json").read_text())
    dl = days(); dset = set(dl); di = {d: i for i, d in enumerate(dl)}
    evs, pseudo = [], []
    for t in TARGETS:
        st = pd.read_parquet(DER / f"stories_{t}.parquet")
        st["kind"] = np.where(st.source == "edgar", "edgar_only",
                      np.where(st.lag_s > 1800, "followup", np.where(st.lag_s > 0, "retimed", "benzinga_time")))
        st["ntype"] = st.categories.map(ntype)
        st = st[st.ntype.notna()].copy()
        st["eff_et"] = st.eff_time.dt.tz_convert(ET); st["day"] = st.eff_et.dt.strftime("%Y-%m-%d")
        st = st[st.day.isin(dset)]
        so = st.day.map(lambda d: session(d)[0]); se = st.day.map(lambda d: session(d)[1])
        st["window"] = np.select([(st.eff_et >= so + pd.Timedelta(minutes=5)) & (st.eff_et < se - pd.Timedelta(minutes=5)),
                                  (st.eff_et >= so) & (st.eff_et < se)], ["main", "edge"], "outside")
        st.to_parquet(DER / f"stories_typed_{t}.parquet", index=False)
        intr = st[st.window != "outside"].sort_values("eff_time")
        # collapse identical effective time (several headlines from one release)
        intr = intr.groupby(["eff_time"], as_index=False).first()
        rows = []
        for cat, g in list(intr.groupby("ntype")) + [("all_news", intr)]:
            fm = pd.Timedelta(minutes=30 if cat == "all_news" else 60); last = None
            for r in g.sort_values("eff_time").itertuples():
                if last is not None and r.eff_time - last < fm: continue
                rows.append(dict(target=t, category=cat, story=f"{r.source}:{r.src_id}", day=r.day, window=r.window,
                                 kind=r.kind, eff_ms=int(r.eff_time.timestamp() * 1000),
                                 bz_ms=int(r.bz_time.timestamp() * 1000) if pd.notna(r.bz_time) else -1,
                                 lag_s=r.lag_s, retime_src=r.retime_src, tone=r.sentiment, title=r.title))
                last = r.eff_time
        ev = pd.DataFrame(rows)
        # matched no-news baseline
        alltimes = pd.concat([st.eff_time, st.bz_time.dropna(), pd.to_datetime(wires(t).t, utc=True)])
        at = np.sort(alltimes.astype("int64").values // 10**6)
        rng = np.random.default_rng(7 + len(t))
        uniq = ev.drop_duplicates("eff_ms")
        for r in uniq.itertuples():
            o, e = session(r.day); tod = r.eff_ms - int(o.timestamp() * 1000)
            i0 = di[r.day]; cand = [dl[j] for j in range(max(0, i0 - 20), min(len(dl), i0 + 21)) if j != i0]
            rng.shuffle(cand); k = 0
            for d in cand:
                o2, e2 = session(d); pm = int(o2.timestamp() * 1000) + tod
                if pm >= int(e2.timestamp() * 1000) - 60000: continue
                j = np.searchsorted(at, pm - 3600000)
                if j < len(at) and at[j] <= pm + 3600000: continue
                pseudo.append(dict(target=t, eff_ms=r.eff_ms, day=d, p_ms=pm)); k += 1
                if k == 5: break
        evs.append(ev)
        print(t, "stories", len(st), "intraday main/edge", (st.window == "main").sum(), (st.window == "edge").sum(),
              "outside", (st.window == "outside").sum(), "events", ev.groupby("category").size().to_dict(), flush=True)
    E = pd.concat(evs, ignore_index=True); P = pd.DataFrame(pseudo)
    E.to_parquet(DER / "events.parquet", index=False); P.to_parquet(DER / "pseudo.parquet", index=False)
    q = []
    for t in TARGETS:
        tick = [t, TARGETS[t]["etf"]] + U[t]["members"]
        e = E[E.target == t].drop_duplicates("eff_ms"); p = P[P.target == t]
        times = [(r.day, r.eff_ms) for r in e.itertuples()] + [(r.day, r.bz_ms) for r in e.itertuples() if r.bz_ms > 0 and r.bz_ms != r.eff_ms] \
              + [(r.day, r.p_ms) for r in p.itertuples()]
        for d, m in set(times):
            o = int(session(d)[0].timestamp() * 1000)
            for tk in tick:
                for off in OFFS: q.append((tk, d, o, m + off * 1000))
    Q = pd.DataFrame(q, columns=["ticker", "date", "open_ms", "ms"]).drop_duplicates()
    Q.to_parquet(DER / "queries_all.parquet", index=False)
    with gzip.open(DER / "queries_pc.csv.gz", "wt", newline="") as f:
        Q[Q.ticker.isin(PC_TICKERS)].to_csv(f, index=False)
    print("events", len(E), "pseudo", len(P), "queries", len(Q), "pc", Q.ticker.isin(PC_TICKERS).sum())


if __name__ == "__main__":
    main()
