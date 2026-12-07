"""1-minute OHLCV fetchers. One interface, several sources; pick in config/prices.json.

All writers are append-only: data/raw/prices/<source>/<SYMBOL>/<YYYY-MM>.parquet is written once
per completed month (never rewritten); a manifest CSV records fetched_at, rows and sha256.
Timestamps are stored as UTC bar-open times; sessions (pre 04:00-09:30, regular 09:30-16:00,
post 16:00-20:00 ET) are tagged downstream.

Sources (see docs/price_sources.md for costs):
  alpaca   - free Basic plan, SIP history since 2016, end must be >15 min old, 200 req/min,
             adjustment=raw|split|all. Needs APCA_API_KEY_ID / APCA_API_SECRET_KEY.
  massive  - Massive (ex-Polygon) Stocks Starter flat files: us_stocks_sip/minute_aggs_v1/YYYY/MM/DD.csv.gz,
             all tickers incl. delisted, unadjusted. Needs MASSIVE_S3_KEY / MASSIVE_S3_SECRET.
  databento- EQUS.MINI (2023-03-28+) or XNAS.ITCH ohlcv-1m; included in US Equities Standard plan.
             Always calls metadata.get_cost first and refuses if cost > max_cost_usd.
"""
import os, json, pathlib, datetime as dt, hashlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "prices"


def _manifest(source):
    p = OUT / source / "manifest.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_text("fetched_at,symbol,month,rows,sha256,file\n")
    return p


def write_month(source, symbol, month, df):
    """Append-only: never overwrite an existing month file."""
    d = OUT / source / symbol
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{month}.parquet"
    if f.exists():
        return False
    df.to_parquet(f, index=False)
    h = hashlib.sha256(f.read_bytes()).hexdigest()
    with _manifest(source).open("a") as m:
        m.write(f"{dt.datetime.now(dt.timezone.utc).isoformat()},{symbol},{month},{len(df)},{h},{f.relative_to(ROOT)}\n")
    return True


def fetch_alpaca(symbols, start, end, adjustment="split"):
    """Multi-symbol 1Min bars from Alpaca SIP (free tier). Yields (symbol, DataFrame)."""
    import requests, pandas as pd, time
    hdr = {"APCA-API-KEY-ID": os.environ["APCA_API_KEY_ID"], "APCA-API-SECRET-KEY": os.environ["APCA_API_SECRET_KEY"]}
    url = "https://data.alpaca.markets/v2/stocks/bars"
    params = {"symbols": ",".join(symbols), "timeframe": "1Min", "start": start, "end": end,
              "feed": "sip", "adjustment": adjustment, "limit": 10000}
    rows, token = {}, None
    while True:
        if token:
            params["page_token"] = token
        r = requests.get(url, headers=hdr, params=params, timeout=60)
        if r.status_code == 429:
            time.sleep(3); continue
        r.raise_for_status()
        j = r.json()
        for s, bars in (j.get("bars") or {}).items():
            rows.setdefault(s, []).extend(bars)
        token = j.get("next_page_token")
        time.sleep(0.31)  # ~195 req/min
        if not token:
            break
    for s, b in rows.items():
        df = pd.DataFrame(b).rename(columns={"t": "ts", "o": "open", "h": "high", "l": "low", "c": "close", "v": "volume", "n": "trades", "vw": "vwap"})
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        yield s, df


def databento_cost(dataset, symbols, start, end, schema="ohlcv-1m"):
    import databento as db
    c = db.Historical(os.environ["DATABENTO_API_KEY"])
    kw = dict(dataset=dataset, schema=schema, symbols=symbols, start=start, end=end, stype_in="raw_symbol")
    return float(c.metadata.get_cost(**kw)), int(c.metadata.get_billable_size(**kw))


def fetch_massive_day(day):
    """Download one day of all-ticker minute aggregates from Massive flat files (S3)."""
    raise NotImplementedError("Phase 2: needs Massive Stocks Starter flat-file credentials")
