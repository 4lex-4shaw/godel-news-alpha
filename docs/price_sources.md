# 1-minute US equity price sources (checked 2026-12-07, list prices, nothing purchased)

Need: 1m OHLCV for target + index members + ETFs (SPY, QQQ, EWN, sector ETFs), ideally all US
stocks, 5 years (Dec 2021 to now), extended hours, no survivorship bias.

| Source | 1m depth | Coverage / survivorship | Ext. hours | Adjustment | Cost (USD) | Size, 5y |
|---|---|---|---|---|---|---|
| **Alpaca Basic** (free account, paper OK) | SIP since 2016 | all CTA/UTP-reported US stocks & ETFs; delisted symbols queryable by symbol but no bulk list | yes (04:00-20:00) | raw / split / all (param) | **$0**; 200 req/min, 10k bars/req, end must be >15 min old | ~1 GB/yr per 100 liquid names as parquet; S&P500+NDX+ETFs ~25-40 GB parquet |
| **Massive (ex-Polygon) Stocks Starter** | 5 yr rolling (back to ~Dec 2021) | flat files = every ticker every day incl. later-delisted (survivorship-free) | yes | unadjusted (splits API to adjust) | **$29/mo**, 1 month is enough (flat files included); Basic free = 2 yrs, no flat files | ~1,250 daily gz files, est. 30-75 GB compressed |
| **Databento US Equities Standard** | OHLCV history from 2018-05-01 included | XNAS.ITCH and other venues since 2018 (single-venue bars); **consolidated EQUS.MINI only from 2023-03-28**; EQUS.ALL not yet historical | yes | unadjusted (corporate actions separate) | **$199/mo** flat (monthly, cancel any time), OHLCV-1m included at $0; usage-based EQUS.MINI ohlcv-1m = $12/GB; $125 signup credits for new accounts | ohlcv-1m = 56 B/bar uncompressed; S&P500+NDX est. ~20 GB, all US est. ~150-200 GB |
| **FirstRate Data Stocks Complete** | from 2000 | 16,327 tickers incl. >7,000 delisted | yes | adjusted + unadjusted both included | **$499.95 one-time** (incl. 1 month updates; then $59.95/mo optional); ETFs are a separate bundle (Stocks+ETFs bundle costs more) | 28 GB zip / 290 GB CSV |
| Tiingo IEX | IEX venue only | IEX prints only (~2-3% of volume) | partial | n/a | free/$30 | not suitable for minute returns |
| Existing on box | daily closes (Yahoo, 2013+) in /workspace/databento-opra/data/prices | – | – | unadjusted daily | – | no 1m equity data on box |

Notes
* Alex's existing Databento plan covers OPRA (options) only. Plans are per data service, so US
  equities would be a separate US Equities subscription. No Databento key is on the box (the OPRA
  pipeline reads it on the Windows PC), so an exact `metadata.get_cost` quote was not possible.
  The plan price and $/GB above are list prices.
* **Godel only reaches back to May 2026 (LLY), Jul 2026 (ASML) and Oct 2026 (TTWO).** The event and
  overnight studies need prices only for those months plus ~1-3 months of lookback for betas and
  correlations. Five years of prices helps only for long-run universe stability and non-news
  baselines.
* AEX: none of these US vendors carries Euronext Amsterdam 1m data. For a US-session study of the
  ASML ADR, use QQQ/SOXX plus US-listed AEX names (ING, PHG, SHEL, UL, RELX, MT, AEG) and EWN
  (thin, many empty minutes). Amsterdam overlaps the US session only 09:30-11:30 ET. A true AEX
  constituent 1m set needs a European vendor (Euronext historical, EODHD, Barchart): not quoted here.

Recommendation: start with **Alpaca free** (S&P 500 + Nasdaq-100 + ETFs, 5y, split-adjusted;
about 2-4 hours of pulling at 200 req/min). For a survivorship-free all-US-stocks archive, buy
**one month of Massive Stocks Starter ($29)** and bulk-download the flat files.

Extended-hours column: Alpaca, Massive and FirstRate minute bars are generally published as
covering 04:00-20:00 ET, but I could not re-confirm it on a vendor page in this pass. Check one sample
day before relying on after-hours news timing.
Size column: estimates from ~56 bytes per OHLCV record and typical liquid-name bar counts, not vendor quotes.

## Massive flat files: purchased and downloading (added 2026-12-07)

* Alex bought 1 month of Massive Stocks Starter on 2026-12-07 ($31.57 incl. tax). Next invoice 2027-01-07;
  plan to downgrade to the free Stocks Basic plan around 2027-01-03. Massive has no Cancel button, only Downgrade.
* Source: S3-compatible Flat Files, endpoint `https://files.massive.com`, bucket `flatfiles`, prefix
  `us_stocks_sip/` (S3 credentials live only in `/home/box/secrets/massive.env` on the box and in an ACL-restricted
  `D:\massive-flatfiles\.env` on the Windows PC; never in git).
* Datasets mirrored (S3 layout kept): `us_stocks_sip/minute_aggs_v1/YYYY/MM/YYYY-MM-DD.csv.gz` and `day_aggs_v1`
  (also listed but not on this plan: `trades_v1`, `quotes_v1`). Columns: ticker, volume, open, close, high, low,
  window_start (ns since epoch UTC), transactions. Unadjusted. Minute bars cover 04:00-19:59 ET (extended hours
  confirmed on 2026-12-04). Only minutes with trades are present (sparse, no empty bars). TTWO, ASML, LLY all present.
* Plan window: the bucket lists back to 2003-09, but GET returns 403 before **2021-12-06**. Allowed window is
  2021-12-06 to the latest published day (2026-12-04 at check time; one trading day lag): 1,255 trading days per
  dataset, 2,510 files, **26.79 GB** (minute 26.5 GB, day 0.29 GB).
* Windows location: `D:\massive-flatfiles\` on WIN-F5A3R9GCJ5S (`us_stocks_sip\...`, `manifest.csv`,
  `logs\download_YYYYMMDD.log`, `logs\progress.json`, `logs\s3_listing_*.csv`, `COMPLETE.txt` when done).
  Downloader is `D:\massive-flatfiles\scripts\massive_downloader.py` (copy in `src/massive_downloader.py`), run by
  Scheduled Task `MassiveFlatFilesDownloader` (at logon + hourly, single instance). Resumable, never overwrites.
* Reading: `pandas.read_csv(path)` handles .csv.gz directly. Convert `window_start` with `pd.to_datetime(ns, utc=True)`.
* To refresh after the plan ends: new days are only fetchable while the plan is active; download everything first.

### Study extract on the box (2026-12-07)
`src/prices.py` streamed 172 daily minute files (2026-04-01..2026-12-04) from S3 and kept 536 study tickers
(S&P 500 + Nasdaq-100 + SPY/QQQ/EWN/XLV/SMH/SOXX/... + US-listed Dutch names) into
`data/prices/minute/YYYY-MM-DD.parquet` (~850 MB, zstd). No raw daily files are stored on the box.

## Massive 1-second bars (REST), added 2026-12-08

* Endpoint: `GET https://api.massive.com/v2/aggs/ticker/{T}/range/1/second/{date}/{date}?adjusted=false&limit=50000&sort=asc` (follow `next_url` if present; `apiKey` must be appended to it).
  Fields per bar: `v, vw, o, c, h, l, t (unix ms UTC), n`. `adjusted=false` so it matches the unadjusted minute flat files.
* **History on our Stocks Starter key:** first day that returns 200 is **2021-12-09** (2021-12-06/07/08 return 403 "plan doesn't include this data timeframe"); latest complete day tested 2026-12-07 (2026-12-08 was partial/DELAYED). So ~3 trading days shorter than the minute flat files at the start.
* **Session coverage varies by era:** early years (2022-2023) often start ~08:00 ET; from 2024 the API returns 04:00-20:00 ET. The 2026-12-07 response also contained 56 bars from Sun 2026-12-06 21:00 ET (overnight session). Files store whatever the API returns for the requested date.
* **Rate:** 40 requests in 4.5 s with no 429 seen; downloader paces at 8 requests/s with backoff.
* **Download:** `src/massive_seconds_downloader.py` (stdlib only), setup `src/massive_seconds_setup_windows.ps1`, trading-day list `src/massive_trading_days.txt` (NYSE sessions).
  Runs on Alex's Windows desktop in `D:\massive-seconds\` as Scheduled Task `MassiveSecondsDownloader` (at logon + hourly, resumable, single-instance lock).
  Layout `D:\massive-seconds\<TICKER>\<YYYY>\<TICKER>_<YYYY-MM-DD>.csv.gz` (csv.gz chosen over parquet: smaller here, ~40% less, and no pyarrow needed on Windows), `manifest.csv`, `logs\progress.json`, `COMPLETE.txt`.
  33 tickers x 1,253 trading days (2021-12-09..2026-12-07) = 41,349 ticker-days. Estimated size ~3-4.5 GB (sampled 3 days x 33 tickers: 2.2 / 2.7 / 5.6 MB csv.gz per day for all 33).
