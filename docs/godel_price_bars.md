# Godel price bars: how far back do 1-second bars go? (probed 2026-12-08)

## Short answer

**We could not measure the 1-second (or 1-minute) depth for TTWO, ASML or LLY.** Two separate blocks:

1. **The symbol-keyed endpoints refuse intraday bars.** `GET /v1-beta/bars` and `POST /v1-beta/panels` at `freq=1S` / `1M` / `1H` return
   `403 not_entitled`: *"Panels at second, minute and hourly frequency need the Intraday Price History add-on, which this account is not subscribed to. Daily panels (freq 1D) need only a Godel Terminal subscription."*
   Only `1D` works for `TTWO:US`, `ASML:US`, `LLY:US`.
2. **The deprecated `POST /v1-beta/aggregates` does serve 1S/1M without that add-on, but only by numeric `seriesId`, and nothing in the public API maps a symbol to a `seriesId`.**
   `GET /v1-beta/instruments`, `/v1-beta/instrument-search`, quotes, panels and documents were all checked: none returns a series id (the docs say "there are no instrument ids yet"). Passing a symbol as `seriesId` is a 400.
   A third-party reverse-engineering repo (Hayden1629/godel_rest) says the Godel *terminal* resolves tickers via `GET /api/v1/search` -> `primary_series_id` on `terminal-api.godelterminal.com`, but that host answers our API key with `401 "API keys authenticate against the Godel API, not this one"`. We did not try to get a terminal session token.

Brute-forcing `seriesId` is not practical: valid ids span roughly 2.5M-6.45M (ids outside return `400 invalid series id`), only ~2-5% of ids have any data in a recent week, and the series are mostly options/other instruments. A scan of ~1,000 sampled ids found no match for TTWO (~232), ASML (~1,330) or LLY (~1,420) daily closes; the only identified series is the docs example **3652420 = S&P 500 index** (matches `SPX:CBOE` daily closes).

## What was measured

| Ticker | Earliest 1D | Earliest 1M | Earliest 1S |
|---|---|---|---|
| TTWO:US | **1997-04-15** (GET /bars) | not measurable (403 / no seriesId) | not measurable (403 / no seriesId) |
| ASML:US | **1995-03-16** (GET /bars) | not measurable | not measurable |
| LLY:US | **1972-06-01** (GET /bars) | not measurable | not measurable |
| *S&P 500 index, seriesId 3652420 (aggregates, for reference only)* | 2005-07-14 | **2023-02-14** | **2025-04-25** |

Each "earliest" was found by scanning forward by month, then by day, and the preceding days/weeks were confirmed empty.
The index row shows that on the aggregates endpoint the intraday history is far shorter than daily: 1S only from Apr 2025, 1M from Feb 2023. **Whether the three stocks behave the same is unknown**; it is only a hint.

Daily coverage check 2021-12-01..2026-12-07 (GET /bars, 1D): 1,259 bars per ticker; the 50 weekday dates without a bar are exchange holidays, no unexpected gaps.

## Quality checks (`src/godel_bars_quality.py`, output `results/godel_bars_quality.json`)

**A. Godel 1S rolled up to 1 minute vs Godel's own 1M bars** (index series 3652420; the only series with 1S we could reach). Days 2026-12-03 and 2026-12-04.
* Open, high, low and close of the rolled-up seconds match the 1M bars in **395/395 and 394/394 minutes**. So the second bars are consistent with the minute bars, and a 1S bar stamped `T` belongs to the minute starting at `floor(T, 1 min)` (the first second of the session is stamped 09:30:01 ET, i.e. no bar at 09:30:00).
* Seconds per minute in regular hours: median 58-59, range 53-60; all 390 regular-session minutes have bars.
* **Not trade-level for this series:** every 1S bar has open = high = low = close, and volume is 0 on all of them. It is an index level sampled once a second, not trades. Stocks may differ; untested.
* **Session coverage:** regular hours plus a short tail after 16:00 ET (last bar 16:03-16:04 ET). **No pre-market bars** (none before 09:30 ET). Massive minute files cover 04:00-20:00 ET.

**B. Godel daily (GET /bars, `adjust=none`) vs Massive minute bars rolled to a daily regular-session bar** (TTWO, ASML, LLY; 2026-12-03 and 2026-12-04).
* Open, high, low: **identical** in all 6 cases.
* Close: identical for TTWO on 12-03; otherwise Godel differs from the last Massive regular-session minute by 0.03-0.6 (e.g. TTWO 12-04: 232.38 vs 232.49; LLY 12-04: 1424.07 vs 1423.49). Godel's daily close looks like the official closing price, Massive's last minute bar is the last trade before 16:00.
* Volume: Godel daily volume is 15-54% higher than Massive's regular-session volume (e.g. LLY 12-03: 2.65M vs 1.86M). Treat volumes as not comparable without checking the definition.
* The direct comparison asked for (Godel 1S -> 1 minute vs Massive minute for the three stocks) **could not be done**, because no Godel 1S data for those stocks is reachable.

## Limits and caveats of `POST /v1-beta/aggregates`

* **25,000-bar cap per response, silently keeping the newest bars.** No cursor, no error, no flag. Example: a 1S request for 2026-12-01..12-08 returned 25,000 bars starting 2026-12-04 20:22 UTC. Always request one day at a time for 1S (a full session is ~22-23k bars) and chunk 1M requests to a few weeks.
* Range is **inclusive on both ends** (`from` and `to`); `from == to` is a 400. Results come back newest first.
* Timestamps are unix **seconds** on aggregates, unix **milliseconds** on GET /bars (values before 1973-03 are below 1e11, so do not guess the unit from magnitude).
* Errors can come back as HTTP 200 with `data: null` + `error`, or as HTTP 400 `{"error": "..."}` (e.g. invalid series id, invalid range).
* Rate limit 60 requests/minute per account, shared with everything else on the key.
* GET /bars daily defaults to `adjust=split_dividend` (ASML and LLY differ from unadjusted); pass `adjust=none` to compare with Massive raw prices.

## How to unblock the 1S question (needs Alex)

1. Ask Godel (a) to enable the **Intraday Price History add-on** on the account, or (b) for the `seriesId` of TTWO:US, ASML:US and LLY:US for the aggregates endpoint. Either lets the probe below finish.
2. Then run `python3 src/godel_bars_probe.py <seriesId> ...`; it checkpoints to `data/state/godel_bars_probe.json` (gitignored) and resumes.

## Files
* `src/godel_bars_probe.py` - paced client for both endpoints; resumable month-then-day earliest-date scan.
* `src/godel_bars_quality.py` - the quality checks above.
