"""Shared helpers for study v2 (2021-12-09 .. 2026-12-07)."""
import pathlib, json
import numpy as np, pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
MIN = ROOT / "data" / "prices" / "minute"
DER = ROOT / "data" / "derived" / "v2"
START, END = "2021-12-09", "2026-12-07"
TARGETS = {"TTWO": dict(index="SP500", etf="SPY", extra=[]),
           "LLY": dict(index="SP500", etf="SPY", extra=["XLV"]),
           "ASML": dict(index="NDX100", etf="QQQ", extra=["EWN", "SMH"])}
# old symbol -> (current symbol, last date the old symbol traded)
ALIASES = {"FB": ("META", "2022-06-08"), "SQ": ("XYZ", "2025-01-20"), "ANTM": ("ELV", "2022-06-27"),
           "FISV": ("FI", "2023-06-06"), "PKI": ("RVTY", "2023-05-15"), "RE": ("EG", "2023-07-06"),
           "FLT": ("CPAY", "2024-03-24"), "ABC": ("COR", "2023-08-29"), "CDAY": ("DAY", "2024-02-01")}
EARLY_CLOSES = {"2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24",
                "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"}


def days():
    return [l.strip() for l in open(ROOT / "src/massive_trading_days.txt") if START <= l.strip() <= END]


def day_close_panel(day, tickers=None):
    """Regular-session 1-minute close grid (09:30..15:59 or 12:59) for one day, ffilled within day,
    old symbols renamed to current."""
    f = MIN / f"{day}.parquet"
    d = pd.read_parquet(f, columns=["ticker", "ts_et", "close"])
    d["ticker"] = d["ticker"].astype(str)
    for old, (new, last) in ALIASES.items():
        if day <= last:
            d.loc[d["ticker"] == old, "ticker"] = new
    if tickers is not None:
        d = d[d["ticker"].isin(tickers)]
    base = pd.Timestamp(day).tz_localize("America/New_York")
    o = base + pd.Timedelta(hours=9, minutes=30)
    end = base + (pd.Timedelta(hours=12, minutes=59) if day in EARLY_CLOSES else pd.Timedelta(hours=15, minutes=59))
    grid = pd.date_range(o, end, freq="1min")
    r = d[(d.ts_et >= o) & (d.ts_et <= end)]
    w = r.pivot_table(index="ts_et", columns="ticker", values="close", aggfunc="last").reindex(grid).ffill()
    return w
