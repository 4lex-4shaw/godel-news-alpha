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
