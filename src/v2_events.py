"""v2 stage A: session events (second precision) + baseline random times -> seconds price queries.

Event time = story published second (UTC -> ET). Intraday events: 09:31:00 <= t0 < session end (the first
minute is skipped so the 'before' price is a regular-session trade, not the opening auction / prior close).
Price at time q = last regular-session 1-second close with bar_start + 1s <= q (forward-filled).
Query offsets (s): -300, -60, 0, 10, 30, 60, 300, 900, 1800, 3600.
Baseline: 20 random session seconds per day (seed = date), same offsets, shared by all targets.
"""
import json, gzip, csv
import numpy as np, pandas as pd
from .v2_common import ROOT, DER, TARGETS, days, EARLY_CLOSES

OFFS = [-300, -60, 0, 10, 30, 60, 300, 900, 1800, 3600]
PC_TICKERS = set(("TTWO ASML LLY APP RDDT UBER NFLX XYZ DASH GOOG AMZN MSFT META MRK JNJ ABBV PFE AMGN BMY GILD VTRS "
                  "VRTX INCY LRCX AMAT KLAC TER MU MRVL AMD INTC AVGO MCHP").split())
ET = "America/New_York"


def session(day):
    b = pd.Timestamp(day).tz_localize(ET)
    return b + pd.Timedelta(hours=9, minutes=30), b + (pd.Timedelta(hours=13) if day in EARLY_CLOSES else pd.Timedelta(hours=16))


def main():
    U = json.loads((DER / "universes_v2.json").read_text())
    dl = days()
    ev_rows, base_rows = [], []
    for t in TARGETS:
        st = pd.read_parquet(DER / f"news_{t}.parquet")
        st = st[st.source.isin(["benzinga", "edgar", "godel"])]
        st["day"] = st["published_et"].dt.strftime("%Y-%m-%d")
        st = st[st["day"].isin(set(dl))]
        for r in st.itertuples():
            o, e = session(r.day)
            t0 = r.published_et.floor("s")
            if o + pd.Timedelta(minutes=1) <= t0 < e:
                ev_rows.append(dict(target=t, story_id=f"{r.source}:{r.src_id}", day=r.day, t0_ms=int(t0.timestamp() * 1000),
                                    open_ms=int(o.timestamp() * 1000), end_ms=int(e.timestamp() * 1000)))
    for d in dl:
        o, e = session(d)
        rng = np.random.default_rng(int(d.replace("-", "")))
        secs = rng.integers(60, int((e - o).total_seconds()) - 60, size=20)
        for s in secs:
            base_rows.append(dict(day=d, t0_ms=int((o + pd.Timedelta(seconds=int(s))).timestamp() * 1000),
                                  open_ms=int(o.timestamp() * 1000), end_ms=int(e.timestamp() * 1000)))
    ev = pd.DataFrame(ev_rows); base = pd.DataFrame(base_rows)
    ev.to_parquet(DER / "intraday_event_times.parquet", index=False); base.to_parquet(DER / "baseline_times.parquet", index=False)
    q = set()
    for t in TARGETS:
        tick = [t, TARGETS[t]["etf"]] + TARGETS[t]["extra"] + U[t]["members"]
        e = ev[ev.target == t]
        for tk in tick:
            for r in e.itertuples():
                for o_ in OFFS: q.add((tk, r.day, r.open_ms, r.t0_ms + o_ * 1000))
            for r in base.itertuples():
                for o_ in OFFS: q.add((tk, r.day, r.open_ms, r.t0_ms + o_ * 1000))
    q = pd.DataFrame(sorted(q), columns=["ticker", "date", "open_ms", "ms"])
    q.to_parquet(DER / "seconds_queries_all.parquet", index=False)
    pc = q[q.ticker.isin(PC_TICKERS)]
    with gzip.open(DER / "seconds_queries_pc.csv.gz", "wt", newline="") as f:
        pc.to_csv(f, index=False)
    print("events", len(ev), ev.groupby("target").size().to_dict(), "baseline", len(base))
    print("queries", len(q), "pc", len(pc), "tickers pc", sorted(pc.ticker.unique()), "rest", sorted(set(q.ticker) - PC_TICKERS))


if __name__ == "__main__":
    main()
