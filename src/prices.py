"""Extract 1-minute bars for the study tickers from Massive flat files (S3), one day at a time.

Streams us_stocks_sip/minute_aggs_v1/YYYY/MM/YYYY-MM-DD.csv.gz (all US tickers, ~25-30 MB/day),
keeps only the study tickers, and writes data/prices/minute/YYYY-MM-DD.parquet. Raw daily files
are never stored on disk. Append-only and resumable: an existing day parquet is never rewritten;
a manifest CSV records extracted_at, rows and tickers per day.

Columns written: ticker, ts_utc (bar open, UTC), ts_et (America/New_York), open, high, low, close,
volume, transactions. Prices are unadjusted.

Usage: python -m src.prices --start 2026-04-01 [--end YYYY-MM-DD] [--workers 4]
Credentials: /home/box/secrets/massive.env (MASSIVE_S3_*). Never logged.
"""
import argparse, csv, datetime as dt, glob, gzip, io, os, pathlib, re, sys, time
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, as_completed

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "prices" / "minute"
MANIFEST = ROOT / "data" / "prices" / "manifest_minute.csv"
LOG = ROOT / "logs" / "prices.log"
ENV = pathlib.Path("/home/box/secrets/massive.env")

EXTRA = ["SPY", "QQQ", "EWN", "XLV", "SMH", "SOXX", "XLC", "IWM", "DIA",
         "ASML", "TTWO", "LLY",
         # US-listed Dutch/AEX names (ADRs or primary US lines) as extra ASML context
         "ING", "PHG", "SHEL", "UL", "RELX", "MT", "AEG", "STLA", "NXPI", "ASX",
         # pre-rename symbols of current index members (needed for the 5-year window)
         "FB", "SQ", "ANTM", "FISV", "PKI", "RE", "FLT", "ABC", "CDAY", "WRK", "PEAK", "DISH", "BRK.B"]


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = f"{dt.datetime.now().astimezone().isoformat(timespec='seconds')} {msg}"
    with LOG.open("a") as f:
        f.write(line + "\n")
    print(line, flush=True)


def study_tickers():
    ref = ROOT / "data" / "reference"
    sp = pd.read_csv(sorted(ref.glob("sp500_constituents_*.csv"))[-1])["Symbol"].astype(str)
    nd = pd.read_csv(sorted(ref.glob("ndx100_constituents_*.csv"))[-1])["symbol"].astype(str)
    t = set(sp) | set(nd) | set(EXTRA)
    # Massive/Polygon uses '.' for share classes (BRK.B, BF.B); Wikipedia list uses '.' too
    return sorted(x.strip().upper() for x in t if x and x != "nan")


def s3_client():
    import boto3
    from botocore.config import Config
    e = {}
    for l in ENV.read_text().splitlines():
        if "=" in l and not l.strip().startswith("#"):
            k, v = l.split("=", 1); e[k.strip()] = v.strip().strip('"').strip("'")
    c = boto3.client("s3", endpoint_url=e.get("MASSIVE_S3_ENDPOINT", "https://files.massive.com"),
                     aws_access_key_id=e["MASSIVE_S3_ACCESS_KEY_ID"],
                     aws_secret_access_key=e["MASSIVE_S3_SECRET_ACCESS_KEY"],
                     config=Config(signature_version="s3v4", retries={"max_attempts": 8, "mode": "standard"},
                                   max_pool_connections=16, read_timeout=120))
    return c, e.get("MASSIVE_S3_BUCKET", "flatfiles")


def list_days(c, bucket, start, end):
    keys = []
    y0, y1 = int(start[:4]), int(end[:4])
    for y in range(y0, y1 + 1):
        for page in c.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=f"us_stocks_sip/minute_aggs_v1/{y}/"):
            for o in page.get("Contents", []):
                m = re.search(r"(\d{4}-\d{2}-\d{2})\.csv\.gz$", o["Key"])
                if m and start <= m.group(1) <= end:
                    keys.append((m.group(1), o["Key"], o["Size"]))
    return sorted(keys)


def extract_day(c, bucket, day, key, tickers):
    out = OUT / f"{day}.parquet"
    if out.exists():
        return day, "skipped", 0
    for attempt in range(1, 7):
        try:
            raw = c.get_object(Bucket=bucket, Key=key)["Body"].read()
            break
        except Exception as ex:
            if attempt == 6:
                raise
            time.sleep(5 * attempt)
    df = pd.read_csv(io.BytesIO(raw), compression="gzip",
                     dtype={"ticker": "string", "volume": "float64", "open": "float64", "close": "float64",
                            "high": "float64", "low": "float64", "window_start": "int64", "transactions": "int64"})
    df = df[df["ticker"].isin(tickers)].copy()
    df["ts_utc"] = pd.to_datetime(df["window_start"], unit="ns", utc=True)
    df["ts_et"] = df["ts_utc"].dt.tz_convert("America/New_York")
    df = df[["ticker", "ts_utc", "ts_et", "open", "high", "low", "close", "volume", "transactions"]]
    df["ticker"] = df["ticker"].astype("category")
    df = df.sort_values(["ticker", "ts_utc"]).reset_index(drop=True)
    tmp = out.with_suffix(f".tmp{os.getpid()}")
    df.to_parquet(tmp, index=False, compression="zstd")
    if out.exists():          # another worker won the race; keep the first, never overwrite
        tmp.unlink(); return day, "skipped", 0
    os.link(tmp, out); tmp.unlink()
    new = not MANIFEST.exists()
    with MANIFEST.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["extracted_at", "day", "s3_key", "s3_size", "rows", "tickers", "file"])
        w.writerow([dt.datetime.now().astimezone().isoformat(timespec="seconds"), day, key, len(raw),
                    len(df), df["ticker"].nunique(), str(out.relative_to(ROOT))])
    return day, "ok", len(df)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-04-01")
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--procs", action="store_true", help="one S3 client per process (CSV parsing is CPU-bound)")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    tickers = set(study_tickers())
    c, b = s3_client()
    days = list_days(c, b, a.start, a.end)
    if a.procs:
        return main_procs(a, days, tickers)
    todo = [d for d in days if not (OUT / f"{d[0]}.parquet").exists()]
    log(f"prices: {len(tickers)} tickers, {len(days)} days in [{a.start},{a.end}], {len(todo)} to extract")
    n = 0
    with ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(extract_day, c, b, d, k, tickers) for d, k, s in todo]
        for fu in as_completed(futs):
            try:
                day, st, rows = fu.result(); n += 1
                log(f"  {day} {st} rows={rows} ({n}/{len(todo)})")
            except Exception as ex_:
                log(f"  ERROR {type(ex_).__name__}: {str(ex_)[:200]}")
    log("prices: done")


def _proc_day(args):
    day, key, tickers = args
    c, b = s3_client()
    try:
        return extract_day(c, b, day, key, tickers)
    except Exception as ex_:
        return day, f"ERROR {type(ex_).__name__}: {str(ex_)[:200]}", 0


def main_procs(a, days, tickers):
    todo = [d for d in days if not (OUT / f"{d[0]}.parquet").exists()]
    log(f"prices: {len(tickers)} tickers, {len(days)} days in [{a.start},{a.end}], {len(todo)} to extract (processes)")
    n = 0
    with ProcessPoolExecutor(a.workers) as ex:
        for day, st, rows in ex.map(_proc_day, [(d, k, tickers) for d, k, s in todo]):
            n += 1; log(f"  {day} {st} rows={rows} ({n}/{len(todo)})")
    log("prices: done")


if __name__ == "__main__":
    main()
