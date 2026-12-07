# godel-news-alpha

What kinds of news drive **idiosyncratic** moves in a single stock, minute by minute, and overnight?

Pilot targets: **TTWO** (Take-Two Interactive), **ASML** (US ADR), **LLY** (Eli Lilly).
News source: [Godel Terminal API](https://platform.godelterminal.com/docs), all languages
(English, Chinese, and the company's home language, e.g. Dutch for ASML).

> Data and API keys are **never** committed. Everything under `data/` and `logs/` is git-ignored.
> The Godel key is read from the `GODEL_API_KEY` env var or a local env file outside the repo.

## Method

1. **Peer universe (per target).** From the target's home index (S&P 500 for TTWO/LLY; see the
   ASML note below), pick the 10 members whose 1-minute log returns correlate most with the
   target's over a short trailing window (default 20 trading days, regular session, first minute
   dropped). Re-estimated monthly with no look-ahead, using point-in-time index membership.
2. **Idiosyncratic returns, two benchmarks, kept separate.**
   * vs **index** (SPY for S&P 500, QQQ for Nasdaq-100): `ar = r_stock - beta * r_index`
   * vs **universe** (equal-weight average of the 10 peers): `ar = r_stock - beta * r_universe`
   Betas come from trailing regular-session minutes only.
3. **Intraday event study.** Each Godel document's `publishedAt` is mapped to the first 1m bar at or
   after it. We measure cumulative abnormal returns over +1/+5/+15/+30/+60/+120 minutes (and a
   -30..-1 pre-drift check), plus abnormal volume. Stories within 5 minutes are merged into one
   episode, and syndicated duplicates are clustered across languages and timed at first appearance.
4. **Reverse mapping.** Find idiosyncratic intraday episodes (large |CAR| against both benchmarks
   compared with non-news minutes at the same time of day) and map each to the news that hit in the
   preceding minutes, so we learn which moves have news and which don't.
5. **Overnight study (separate).** `ln(open_5min / prior close)` for stock, index and universe,
   giving an abnormal overnight gap. It is regressed on the news published between 16:00 ET and
   09:30 ET, by type, language, source type and timing (after the close vs pre-market).
6. **News typing.** Rules on `sourceTypes` and titles first (earnings/guidance, M&A, product/launch,
   FDA/trial, export controls/policy, analyst action, management, litigation, capital return,
   sector wrap, broadcast noise). Then an optional LLM pass for multilingual leftovers. Results per
   type: mean/median CAR, sign hit-rate, day-clustered t-stats, and placebo distributions.

## Data

| Input | Source | Status |
|---|---|---|
| News | Godel `GET /v1-beta/documents` (by `symbols` and by multilingual `phrase`) | see `docs/godel_inventory.md` |
| 1m OHLCV, US stocks + ETFs | to be decided, see `docs/price_sources.md` | pending Alex's decision |
| Index membership | S&P 500 (Wikipedia), Nasdaq-100 (Nasdaq API), AEX (Wikipedia), snapshots in `data/reference/` | current snapshot; point-in-time from change logs later |

Important constraint: Godel's per-symbol archive is **shallow**. The earliest tagged docs are
LLY 2026-05-01, ASML 2026-07-13 and TTWO 2026-10-16, so the event study covers months, not 5 years.
See `docs/godel_notes.md`.

## Layout

```
config/targets.json      targets, benchmarks, Godel symbols/phrases, study windows
src/godel_fetch.py       resumable, append-only Godel puller (windowed, split-on-full-page, dedupe by id)
src/godel_stats.py       archive inventory -> docs/godel_inventory.md
src/prices.py            1m price fetchers (Alpaca / Massive flat files / Databento), append-only
src/universe.py          correlation-based peer universe
src/abnormal.py          rolling beta, abnormal returns vs index / universe
src/event_study.py       intraday event study (spec)
src/overnight.py         overnight gap study (spec)
src/classify.py          news-type classification (spec)
run_godel_pull.sh        background runner (safe to re-run; resumes)
```

## Run

```bash
pip install -r requirements.txt
export GODEL_API_KEY=...            # or GODEL_ENV_FILE=/path/to/godel.env
./run_godel_pull.sh                 # appends to data/raw/godel/<query>/<YYYY-MM>.jsonl
python3 src/godel_stats.py
```

Storage rule: raw data is append-only and every record carries a `fetched_at` UTC timestamp. Past
records are never rewritten. Re-runs re-scan only the last few days for late-arriving documents.
