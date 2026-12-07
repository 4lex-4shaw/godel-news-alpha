"""Regular-session 1-minute close panel (wide: minute x ticker), built from data/prices/minute/*.parquet.

* Regular session 09:30-15:59 ET bar starts (half days end 12:59, from the NYSE early-close
  calendar). Grid is every minute of the session; a ticker's close is
  forward-filled within the day (no trade in a minute = unchanged price); no fill across days.
* Also returns a small extended-hours long table for the targets/benchmarks (for diagnostics).
Cached once per build tag at data/derived/panel_close_<build>.parquet (never overwritten).
"""
import pathlib, datetime as dt
import numpy as np, pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
MIN = ROOT / "data" / "prices" / "minute"
DER = ROOT / "data" / "derived"


# NYSE scheduled 13:00 early closes (post-market trades after 13:00 exist, so detect by calendar)
EARLY_CLOSES = {"2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24", "2027-11-26", "2027-12-24"}


def _day_panel(f):
    d = pd.read_parquet(f, columns=["ticker", "ts_et", "close"])
    d["ticker"] = d["ticker"].astype(str)
    day = d["ts_et"].iloc[0].normalize()
    o = day + pd.Timedelta(hours=9, minutes=30)
    half = str(day.date()) in EARLY_CLOSES
    end = day + (pd.Timedelta(hours=12, minutes=59) if half else pd.Timedelta(hours=15, minutes=59))
    grid = pd.date_range(o, end, freq="1min")
    r = d[(d.ts_et >= o) & (d.ts_et <= end)]
    w = r.pivot_table(index="ts_et", columns="ticker", values="close", aggfunc="last")
    w = w.reindex(grid).ffill().astype("float32")
    w.index.name = "ts_et"
    return w, half


def build(build=None):
    build = build or dt.date.today().strftime("%Y%m%d")
    out = DER / f"panel_close_{build}.parquet"
    if out.exists():
        return pd.read_parquet(out)
    DER.mkdir(parents=True, exist_ok=True)
    parts, halves = [], []
    for f in sorted(MIN.glob("*.parquet")):
        w, half = _day_panel(f)
        parts.append(w)
        if half:
            halves.append(f.stem)
    p = pd.concat(parts).sort_index()
    p.to_parquet(out)
    (DER / f"panel_halfdays_{build}.txt").write_text("\n".join(halves))
    return p


def returns(panel):
    """1-minute log returns within each day (first bar of each day = NaN, so no overnight gaps)."""
    lp = np.log(panel.astype("float64"))
    r = lp.diff()
    day = panel.index.normalize()
    first = np.r_[True, day[1:] != day[:-1]]
    r.iloc[first] = np.nan
    return r


def session_bounds(panel):
    day = panel.index.normalize()
    s = pd.Series(panel.index, index=panel.index)
    g = s.groupby(day)
    return g.min(), g.max()
