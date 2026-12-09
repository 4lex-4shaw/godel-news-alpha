# godel-news-alpha

What kinds of news drive **idiosyncratic** moves in a single stock, minute by minute and overnight?

Pilot targets: **TTWO** (Take-Two Interactive), **LLY** (Eli Lilly), **ASML** (US ADR).
News: [Godel Terminal API](https://platform.godelterminal.com/docs), filtered to English, Chinese, and the
home language (Dutch for ASML). Prices: Massive (ex-Polygon) Stocks Starter flat files, SIP 1-minute bars.

> Data and API keys are **never** committed. `data/`, `logs/`, `*.env`, `*.parquet` and `*.jsonl` are git-ignored.
> Only small result files (markdown, CSV, PNG) under `results/<date>/` are committed.

v1 results (Godel, 7 weeks): [`results/2026-12-07/summary.md`](results/2026-12-07/summary.md)

**Latest results (v2, 5 years, second-level): [`results/2026-12-08/summary.md`](results/2026-12-08/summary.md)**
v2 covers 2021-12-09 to 2026-12-07 and uses Benzinga News + SEC EDGAR (to the second) as the primary news, Godel as a supplement, and Massive 1-second bars with horizons from 10s to 60m.
**Headline:** stories coincide with 1.3–2x larger idiosyncratic moves from 10s onward, and with 1.6–2.3x larger overnight gaps vs no-news nights. Direction is not predictable intraday after FDR. Overnight, the headline sentiment sign predicts the open (LLY FDA/analyst nights +42–61 bps, ASML analyst nights +111–146 bps; q about 0.08).
**Intraday-only deep dive (v3: retimed to first release, 1s–60m, no overnight): [`results/2026-12-08/intraday.md`](results/2026-12-08/intraday.md)**

v2 code: `src/v2_*.py`, `src/classify_bz.py`, `src/edgar_headlines.py`, `src/seconds_rest.py`, `src/seconds_sample_pc.py`; the steps are in `run_v2.sh`.



## TL;DR (run 2026-12-07; news window 2026-10-19 to 2026-12-04, about 34 trading days)

**The main result is a magnitude effect, not a direction effect.** For TTWO and LLY, the 15-minute
idiosyncratic move after a story is about **1.3x** the normal size for that time of day. This holds
against both the index ETF and the peer universe (t about 2.1-2.9). ASML shows **no excess**
(1.0-1.1x). No category's *signed* mean CAR survives a Benjamini-Hochberg multiple-testing
correction (q < 0.10). Read the category numbers below as hypotheses to test, not as findings.

| | TTWO | LLY | ASML |
|---|---|---|---|
| Peer universe (top-10 1m corr, S&P 500 / NDX) | APP, RDDT, UBER, NFLX, XYZ, DASH, GOOG, AMZN, MSFT, META (corr 0.20-0.30; unstable: 2/10 overlap with Apr-Jun) | MRK, JNJ, ABBV, PFE, AMGN, BMY, GILD, VTRS, VRTX, INCY (0.28-0.49; 9/10 stable) | LRCX, AMAT, KLAC, TER, MU, MRVL, AMD, INTC, AVGO, MCHP (0.62-0.78; 8/10 stable) |
| Deduped stories in window | 3,730 | 1,358 | 701 (only 1 Dutch) |
| Mean \|15-min CAR\| after story vs normal: vs ETF / vs universe | 1.35x (t 2.8) / 1.31x (t 2.4) | 1.33x (t 2.3) / 1.34x (t 2.1) | 1.11x (t 1.0) / 1.11x (t 1.0) |
| Idiosyncratic 15-min episodes (\|z\|>=3) with a story nearby, vs base rate | 85-88% vs 56% (lift 1.5-1.6) | 56-59% vs 48% (lift 1.2) | 24-27% vs 21% (lift 1.2-1.3) |
| Strongest category signals (none survive BH) | **earnings/guidance:** +97 bps vs SPY / +89 bps vs universe at 60 min (n=17, 13 days, hit 76%/65%, t 2.5). **Analyst rating:** +30 bps at 15 min (n=8, t 1.5; sentiment-signed t 2.8). **Sales/reception & product launch:** 1.5-1.8x normal \|CAR\| at 60 min (t 2.8-3.2), no reliable direction | **Regulatory/FDA:** +23 bps vs universe at 30 min (n=20, hit 80%, t 2.1). **Earnings/guidance:** headline sentiment *reverses* by 60 min (signed -20 to -38 bps, t -2.4 to -2.8) | **Macro/sector headlines:** the 1-min move after them is *smaller* than normal (0.5-0.6x, BH q 0.01-0.06), so ASML moves with its sector, not on the headline. **"Market move" headlines:** signed CAR -16 to -20 bps at 15-30 min (t -3; reversal after "ASML shares rise" headlines). **Patent headlines:** -19 to -25 bps at 15-60 min (n=10-11 on only 7 days; likely a timing artefact) |
| Overnight (prev close -> 09:35) | Mean \|abnormal gap\| 142 bps vs SPY. Earnings/guidance nights 227 bps vs 56 bps other nights (Welch t 3.1); sales/reception nights 4-6x (BH q 0.003 at 09:45, but only 4 comparison nights) | Every night had news; +65 bps/night mean vs SPY (+40 vs universe), t about 2: a post-earnings (Oct 29-30) drift, not a news-type effect | Earnings-guidance nights: sentiment-signed +71 bps vs QQQ (n=14, t 3.1). Export-control nights had *smaller* gaps (0.6-0.8x). Capital-return nights +134/+162 bps (n=6; routine Monday buyback notices, so mostly a weekend effect) |

### Per-stock reading

* **TTWO.** News flow was dominated by the GTA VI launch (Nov 19, 2026). Earnings/guidance stories
  (Q2 FY27 on Nov 10) are the one category with a consistent positive post-story drift on both
  benchmarks. Launch, review and sales coverage brings bigger idiosyncratic swings (1.5-1.8x)
  without a consistent sign. The largest episodes (Nov 10 09:47 -543 bps; Nov 19-24 opens) line up
  with earnings and launch-week stories. The universe is a loose "high-beta consumer tech" basket
  (the best correlation is only 0.30), so the universe benchmark is only slightly better than SPY.
* **LLY.** The peer universe (big pharma) is tight and stable. Godel had almost no LLY coverage
  before Oct 19, which is why the Aug 5 Q2 jump (+747 bps overnight) has no matched story. In the
  window, FDA/regulatory stories show the cleanest positive intraday drift vs peers. Earnings
  headlines whose wording reads positive tend to fade within the hour.
* **ASML.** Semiconductor-equipment peers explain most of ASML's minute variance (corr up to 0.78).
  Godel's ASML stream is mostly patents, sector wraps and China/export-control politics, and none
  of these produce excess idiosyncratic moves intraday. Overnight, earnings-tone and buyback
  headlines line up with the gap direction (small n). The home-language (Dutch) feed is effectively
  empty: 1 story.

## Method

1. **Universe.** For each target, take the 10 members of its index with the highest correlation of
   regular-session 1-minute log returns. The window is the **last 60 trading days**
   (2026-09-11..2026-12-04), dropping the first minute of each day (opening auction / overnight gap)
   and requiring at least 80% non-missing minutes. ETFs, the target itself and second share classes
   are excluded. Members are the current Dec-2026 S&P 500 (TTWO, LLY) or Nasdaq-100 (ASML) lists,
   which carries a survivorship caveat. The first-60-day universe (Apr-Jun) is reported for
   stability. *Why 60 days:* it covers the whole news window, is long enough for stable 1-minute
   correlations (about 23k minutes), and is short enough to reflect current co-movement.
2. **Benchmarks, kept separate.** (a) The index ETF: SPY for S&P 500 targets, QQQ for ASML, plus EWN
   as an extra Netherlands/AEX proxy. (b) The equal-weight mean of the 10 peers' 1-minute returns.
   `AR_t = r_t - beta_d * r_bench,t`, with `beta_d` estimated by OLS on the **prior 20 trading days**
   of non-overlapping 5-minute returns (no look-ahead; 5-minute bars reduce asynchronous-trading
   attenuation).
3. **News.** All Godel queries are merged and deduped by doc id. A document is relevant if its
   title mentions target keywords (company, products, franchise, CEO, Chinese/Japanese names), or
   if it is ticker-tagged with the target **and** either tags at most 3 tickers or lists the target
   among its first 2 (Godel orders tickers by salience). Dropped: 13F/424B2/FWP-type filings,
   filings not about the target, and TV broadcast-slot transcripts. Kept languages: en, zh
   (hans/hant), and nl for ASML. **Story dedupe:** the same normalised title (mojibake repaired,
   [source] tags stripped) within 48 h counts as one story, timed at its first appearance.
   **Window:** Godel is sparse before the first week with 20 or more stories, which is
   2026-10-19 for all three targets, so the study starts there.
4. **Classifier** (`src/classify.py`). A deterministic multilingual regex classifier (en/zh/nl/ja),
   multi-label. Categories: earnings_guidance, analyst_rating, product_launch, sales_reception,
   clinical_trial*, regulatory_approval, drug_pricing_policy*, export_controls_china*,
   china_related, patent_ip, legal, m_and_a, management, capital_return_financing, sec_filing,
   fund_holdings, macro_sector, market_move, franchise_buzz (TTWO GTA/Rockstar coverage with no
   harder hook), other. Starred categories apply only to the relevant target. It also assigns a
   small lexicon sentiment (+1/0/-1) used for "signed" CARs.
5. **Intraday event study** (`src/event_study.py`). `t0` = publishedAt floored to the minute, and
   only stories during the regular session count. `CAR(h)` = sum of AR over bars t0..t0+h-1, i.e.
   from the last price before the story minute to h minutes later, within the same session. Event
   dedupe: a (target, category) event must have no same-category story in the prior 60 min (30 min
   for `all_news`). Reported per category, benchmark and horizon (1/5/15/30/60):
   * n and distinct days
   * mean and median CAR (bps), hit rate and t
   * mean |CAR| vs the unconditional mean |CAR_h| over all session minutes (ratio, and t on the difference)
   * sentiment-signed CAR
   * Benjamini-Hochberg q-values across all tests with n >= 8
6. **Episodes** (`src/episodes.py`). Rolling 15-minute CAR is standardised by its standard
   deviation *at the same minute of day*. Episodes are |z| >= 3 and at least 30 min apart. Each is
   matched to stories with t0 in [start-15 min, end] and compared with the share of all 15-minute
   windows that have a story, overall and per category (lift).
7. **Overnight** (`src/overnight.py`). `ln(P(09:35 or 09:45) / P(prior 15:59 close))` for the
   stock, the ETF and the universe, giving an abnormal gap with the same beta. Each night is tagged
   with the categories of stories published from the prior session end to 09:30, weekends included.
   For each category: mean/median/hit/t, plus mean |gap| vs nights *without* that category (Welch
   t). "No news" is not usable as a baseline because almost every night had news in the window.

## Caveats (read before trading anything)

* **Short history and small samples.** About 34 trading days of dense Godel coverage; most category
  cells have n=8-60 events on 7-28 distinct days. Events within a day are not independent; the t
  stats are plain, not day-clustered. With about 1,000 tests, around 50 have |t|>2 by chance, and
  essentially nothing directional survives BH correction.
* **Regime.** The TTWO window *is* the GTA VI launch, and the LLY window is Q3 earnings plus
  orforglipron/retatrutide news. These are not representative periods.
* **Timestamps.** About 85-90% of Godel timestamps are rounded to the minute, and many sources
  (newspapers, portals) publish hours after the wire. A "story minute" is first appearance in
  Godel, not the true wire time. Pre-event drift (see `car_path_*.png`) partly reflects this.
* **Classifier.** It is regex-based. Spot checks are reasonable, but there are misfires (e.g.
  patents vs approvals was fixed; "results" in trial vs earnings headlines). The sentiment lexicon
  is crude, so only about 15-25% of events get a non-zero sign.
* **Universe.** Built from current index members and from the last 60 days, which overlaps the
  event window (a mild look-ahead in peer *selection*; betas are strictly prior). TTWO's universe is
  weak and unstable.
* **Prices.** Unadjusted SIP minute bars. One split appears in the sample (KLAC 2026-06-12, about
  10:1), but it falls outside the news window and only affects that one overnight return. Other
  >25% gaps (INTC, RDDT 2026-10-30; APP 2026-11-05) are real earnings moves of universe members.
  The prior close is the 15:59 bar, so the 16:00 closing auction print is excluded. EWN is thin
  (21 of 34 nights have a 09:34 print).
* **ASML's home market.** No Euronext Amsterdam minute data; ASML's US-hours ADR trading overlaps
  Amsterdam only 09:30-11:30 ET. Only 4 Dutch Godel docs exist (1 relevant).

## Reproduce

```bash
python -m src.godel_fetch ...            # Godel pull (resumable; key from env, never committed)
python -m src.prices --start 2026-04-01  # stream Massive flat files -> data/prices/minute/*.parquet (study tickers only)
python -m src.run_study --build 20261207 # news build + panel + universes + event/episode/overnight study -> results/<date>[_HHMM]/
```
`src/prices.py` reads S3 credentials from `/home/box/secrets/massive.env`. Derived caches
(`data/derived/*_<build>.parquet`) are written once per build tag and never overwritten. Each run
writes a new results folder.

## Layout

```
config/targets.json           targets, benchmarks, Godel symbols/phrases
src/godel_fetch.py            resumable, append-only Godel puller
src/godel_stats.py, godel_target_stats.py   archive inventories -> docs/
src/prices.py                 Massive flat files (S3) -> per-day parquet of study tickers (append-only)
src/panel.py                  regular-session 1m close panel, returns, half-day calendar
src/universe.py               correlation-based peer universe
src/abnormal.py               prior-20-day 5-min beta, minute abnormal returns
src/news.py                   relevance filter, language filter, story dedupe, classification
src/classify.py               multilingual rule classifier + lexicon sentiment
src/event_study.py            intraday event study
src/episodes.py               idiosyncratic episode detection + news matching
src/overnight.py              overnight gap study
src/run_study.py              orchestration, tables, charts -> results/<date>/
src/massive_downloader.py     full 5y flat-file mirror (runs on the Windows box -> D:\massive-flatfiles)
docs/                         Godel notes/inventory, price-source comparison, index decision
results/<date>/               summary.md, *_stats.csv, episodes, overnight nights, PNG charts
```

## News sources
See `docs/news_sources.md` for the 5-year news-source comparison (Massive/Benzinga-aggregated news, EDGAR, PR Newswire, GDELT, Eastmoney, EODHD, paid options) and fetchers in `src/`.
