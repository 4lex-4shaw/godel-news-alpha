# Study v2: news-driven idiosyncratic moves in TTWO, LLY and ASML, 2021-12-09 to 2026-12-07 (run 2026-12-08)

**News sources**
- **Primary: Benzinga News.** From the Massive add-on. `published` is in UTC to the second. Stories are deduped on `benzinga_id` and HTML-unescaped.
- **Primary: SEC EDGAR.** Filing `acceptanceDateTime` is to the second. EX-99 press-release text was used for 8-K and 6-K filings.
- **Supplement: Godel.** 2026-10-19 to 2026-12-04 only, in en, zh and nl.

**Prices**
- Massive 1-second bars, with the last trade forward-filled.
- 23 tickers come from `D:\massive-seconds`, sampled on the PC.
- ETFs and the universe members not in that mirror were pulled from Massive REST: SPY, QQQ, EWN, XLV, SMH, CRM, ADSK, PYPL, TWLO, CRWD, ADBE, ABT, ZTS, NVDA, ADI, plus SQ for XYZ before 2025-01-21.
- Betas, universe selection and the overnight study use SIP 1-minute flat files.

Files in this folder: `intraday_event_stats.csv`, `overnight_stats.csv`, `intraday_events.csv.gz`, `overnight_nights.csv.gz`, `tables.md` and `car_by_horizon_<T>.png`.

## Method (changes from v1 are marked *new*)

1. **Universe.** For each target, the 10 index members with the highest correlation of regular-session 1-minute log returns over the **whole 5-year window** (*new*). The first minute of each day is dropped, members need at least 80% coverage, and old symbols are mapped to current ones (FB to META, SQ to XYZ, ANTM to ELV and others). The index is the current S&P 500 for TTWO and LLY and the Nasdaq-100 for ASML. Per-year top-10 lists are in `data/derived/v2/universes_v2.json`.
   - **TTWO:** CRM, XYZ, MSFT, NFLX, AMZN, ADSK, PYPL, TWLO, CRWD, ADBE. Correlation 0.27–0.29. Overlap with the per-year top-10 is 4–7 of 10, so this universe is unstable.
   - **LLY:** MRK, JNJ, ABBV, PFE, BMY, AMGN, GILD, VRTX, ABT, ZTS. Correlation 0.20–0.35. Overlap is 7–9 of 10, except in **2024, when LLY traded with mega-cap tech/AI (overlap 1 of 10)**.
   - **ASML:** AMAT, LRCX, KLAC, TER, NVDA, MRVL, AMD, MCHP, ADI, MU. Correlation 0.50–0.62. Overlap is 7–9 of 10.
2. **Abnormal return.** `AR_h = r_target(t0 to t0+h) - beta_d * r_bench(t0 to t0+h)`.
   - Benchmarks: (a) the index ETF (SPY for TTWO and LLY, QQQ for ASML) and (b) the equal-weight mean of the 10 peers' log returns over the same seconds window.
   - `beta_d` is an OLS slope on the **prior 20 trading days** of 5-minute returns, so there is no look-ahead.
   - Median betas: TTWO 0.85 vs SPY and 0.49 vs universe; LLY 0.58 / 0.86; ASML 1.13 vs QQQ and 0.71 vs universe.
3. **Event time** is the story's publication second (*new*; v1 used Godel's minute-rounded time).
   - The price "at t" is the last regular-session 1-second close strictly before t.
   - Horizons: **10s, 30s, 1m, 5m, 15m, 30m, 60m** (*new*), plus pre-event windows of -5 min and -1 min.
   - Intraday events need 09:31:00 <= t0 < session end. A horizon counts only if it ends before the close.
   - Freshness rule as in v1: no same-category event in the prior 60 minutes (30 minutes for `all_news`).
4. **Relevance and dedupe.**
   - A Benzinga story counts if its title mentions the target or it tags 3 or fewer tickers including the target.
   - Identical normalised titles within 48 h count as one story.
   - `all_news` excludes machine-written items (`auto_filler`, `options_activity`, `short_interest`).
5. **Classifier.** The v1 regex classifier, plus Benzinga channel mappings (analyst ratings, earnings, guidance, fda, m&a, legal, movers ...), plus new labels: `auto_filler`, `options_activity`, `insider_holdings`, `short_interest`, `earnings_preview`, `multi_stock_digest`. EDGAR 8-K items map to categories (2.02 to earnings_guidance, 5.02 to management, and so on). Sentiment is v1's headline lexicon.
6. **Statistics.**
   - Per (target, benchmark, category, horizon): n, distinct days, mean, median, hit rate.
   - **Day-clustered t and p** (*new*).
   - Mean |AR| against an **unconditional baseline** of 20 random session seconds per day (25,060 draws) with the same horizons, giving a ratio and a clustered t.
   - A sentiment-signed mean.
   - **Benjamini-Hochberg q** across all primary-source tests with n >= 15. Directional, magnitude and signed tests are corrected as separate families, each pooled over the 3 stocks, 2 benchmarks, all categories and 7 horizons.
7. **Overnight.**
   - `ln(P(09:30+k) / P(prior 15:59 bar close))` for k = 1, 5, 15 and 30 minutes, made abnormal with the same betas.
   - Nights are tagged with Benzinga and EDGAR stories published between the prior close and 09:30, weekends included.
   - Each category is compared with **nights without news** (Welch t on |abnormal|) and with nights without that category. A signed (sentiment) test is also reported.
   - BH correction is applied over all overnight tests with n >= 10.
   - Peers' split-day overnight returns (|r| >= 30%) are dropped. Prices are unadjusted.

Sample: 1,253 sessions and 1,252 nights. Intraday story events at the second: TTWO 1,277, LLY 1,766, ASML 656 (before the freshness rule).

## Headline results

### Across all three stocks
- **The effect is on size, not direction.** No *directional* intraday category survives BH: the smallest q is 0.69 over about 1,700 tests.
- What is robust is that **idiosyncratic moves after Benzinga or EDGAR stories are larger than at random times.** Against the universe, `all_news` |AR| runs at:
  - **TTWO:** 1.6–2.0x normal (q < 0.001 at every horizon from 10s to 60m)
  - **LLY:** 1.3–1.45x (q < 0.001)
  - **ASML:** 1.35–1.9x (q 0.001–0.05)
- **Speed:** the excess size is already there at **10 seconds** (TTWO 2.0x, LLY 1.45x, ASML 1.5x) and stays flat in ratio terms out to 60 minutes. Price reacts within seconds of Benzinga's timestamp and there is no slow drift on average.
- **Caveat:** |AR| in the **5 minutes *before*** the story is as large as after (TTWO all_news 20.8 bps before vs 22.9 after; LLY 14.0 vs 13.6; ASML 16.1 vs 16.3). Many stories land in already-volatile windows or are written about the move (`market_move`). The magnitude effect is therefore partly reverse causality and news clustering, not a pure response.

### TTWO (vs universe; the ETF numbers are within a few bps)
- **Analyst ratings** (n=130 events on 94 days):
  - |AR| is **2.1–2.4x normal** from 10s to 30m: 11.6 bps vs 5.5 at 1m, 45 vs 19 bps at 15m (q_abs 0.001–0.03).
  - Direction is positive: +3.5 bps at 1m (p 0.04), +7.7 bps at 5m, +11.3 bps at 15m and +10.6 bps at 30m, hit rate 54–58%. None of these survives BH (q 0.87).
- **Earnings/guidance** (n=32): |AR| 1.9–2.3x (q_abs 0.01 at 5–15m). The mean is near zero, so the sign is not predictable from the headline.
- **"Market move" headlines** (n=36): |AR| 3–4x (q_abs 0.003–0.05), with the mean drifting -24 bps by 60m. This category is reactive.
- **Franchise (GTA/Rockstar) buzz** (n=25): +44 bps at 30m (p 0.11). Not significant.

### LLY
- **Earnings/guidance** (n=110 on about 110 days): the strongest magnitude cell in the study.
  - |AR| is **1.8–2.1x normal from 10s to 60m**: 4.8 vs 2.3 bps at 10s, 32.7 vs 17.7 bps at 15m (q_abs < 0.001).
  - The mean is about 0 at 10s–5m and +4.6 to +6.4 bps at 15–60m. Not significant.
- **Regulatory/FDA** (n=141):
  - A small **positive** move: +1.0 bps at 10s (p 0.02, q 0.72) and +5.7 bps at 30–60m.
  - The sentiment-signed move is +8.6 bps at 15m and +10.1 bps at 30m (p 0.03–0.04, q 0.86).
  - |AR| only 1.15–1.34x.
- **Analyst ratings** (n=270): |AR| 1.2–1.3x (q_abs 0.02–0.05), mean +3.7 to +4.8 bps at 30–60m. Not significant.
- **Legal** (n=49): negative, -1.6 bps at 10s and -2.6 bps at 1m (p 0.03–0.05). Not significant after BH.
- **Clinical-trial headlines** (n=181): |AR| 1.2–1.4x early, no direction.

### ASML
- **Earnings/guidance** (n=46–49): |AR| **2.4–3.4x normal** at 5–60m (45.6 vs 18.7 bps at 30m, q_abs 0.06). The mean is negative (-6 to -11 bps at 5–60m) but not significant.
- **Analyst ratings** (n=64): +2.3 bps vs QQQ at 1m (p 0.02). Signed +3.7 bps at 1m (p 0.016). Neither survives BH.
- **Macro/sector headlines** (n=15): -20 bps at 30m (p 0.01, q 0.69). **China-related** (n=25): +15 bps at 60m (p 0.015). Both are small samples.

## Overnight (prior close to first minutes)

The 5-year Benzinga sample has real "no-news" nights, which the 7-week Godel window in v1 did not. Mean |abnormal gap to 09:35| vs universe:

| | no-news nights | news nights | ratio |
|---|---|---|---|
| TTWO | 53.6 bps (n=1,005) | 123.8 bps (n=247) | **2.3x** |
| LLY | 58.2 bps (n=635) | 96.8 bps (n=615) | **1.66x** |
| ASML | 81.5 bps (n=1,062) | 131.0 bps (n=190) | **1.6x** |

All three are significant (q_abs < 0.001).

**Category multiples (|gap| vs no-news nights, k=5, universe):**
- **TTWO:** periodic report 7.7x, market_move 7.5x, sales/reception 7.0x, earnings/guidance 6.0x (321 bps, n=37), product launch 3.2x, analyst rating 3.1x (n=113). All q_abs <= 0.01.
- **LLY:** sales/reception 5.7x, SEC filing 4.9x, earnings/guidance 3.3x (193 bps, n=113), clinical trial 2.2x (n=195). All q_abs < 0.001.
- **ASML:** sales/reception 3.6x, product launch 3.3x, macro 3.1x, earnings/guidance 2.7x (217 bps, n=44).

**Direction (the only cells with q < 0.10).** The headline-sentiment-signed gap is **positive**: the lexicon sign of overnight headlines predicts the direction of the open.
- **LLY:** all news nights +42.7 bps at 09:31 vs SPY (n=295, q 0.076). Regulatory/FDA nights +47 to +61 bps (n=78–83, q 0.076–0.085). Analyst-rating nights +42 bps (n=104, q 0.076).
- **ASML:** analyst-rating nights **+111 to +146 bps** (n=29, q 0.076–0.085). China-related +140 to +155 bps (n=20, q 0.085–0.096).
- **TTWO:** all news nights +77 bps at 09:45 (n=100, q 0.094).
- **Unsigned mean gaps:** none survives BH. The smallest is LLY's all-nights drift of +15.6 bps vs universe (q 0.21).

## Godel supplement (2026-10-19 to 2026-12-04; Benzinga is English only)
- **Godel all stories:** TTWO 210 fresh events, with |AR| 2.0–2.3x normal (q < 0.002). ASML 82 events at 0.8–1.1x. LLY 183 events at 1.0–1.2x.
- **Benzinga + EDGAR in the same weeks:** only 12 (TTWO), 37 (LLY) and 6 (ASML) fresh intraday events. Godel's breadth is far larger in that window.
- **Godel non-English** (zh, plus 1 nl): 7–11 events per stock, with nothing detectable at that n. The Japanese and Dutch Godel feeds are effectively empty for these targets: the v1 build kept en/zh/nl and found 0 ja and 1 nl relevant story.
- **Coverage gap:** the 5-year primary sample has no Chinese, Japanese or Dutch press at all.

## Caveats
- **Benzinga is not the market wire.** Its `published` second is when Benzinga posted, which can trail a company press release (EDGAR or newswire) or a broker note by seconds to minutes. The pre-event |AR| matching the post-event |AR| suggests many stories arrive *after* the move starts. Effects measured from Benzinga time therefore understate the true speed and are not tradable as is.
- **Benzinga single-name coverage is thin** for TTWO (about 270 fresh intraday all_news events in 5 years) and ASML (about 220), compared with Godel's density in late 2026. A no-story window is not the same as no news.
- **Multiple testing.** About 1,700 intraday and about 500 overnight tests. Report only the q-values. Directional intraday effects are hypotheses at best.
- **Classifier.** Rules-based, with crude sentiment: only about 40% of events get a non-zero sign. Channel labels are trusted only for stories tagging 3 or fewer tickers.
- **Universe look-ahead.** Peers are picked on 5-year correlations that include the event period. Betas are strictly prior. Index membership is as of Dec 2026, so there is survivorship bias.
- **Prices.**
  - Unadjusted SIP. Overnight uses the 15:59 bar close, so the closing auction is excluded.
  - Second bars exist only where trades printed; the last trade is forward-filled. Thin names (EWN) have gaps.
  - The first 20 sessions of beta use fewer prior days. The plan's 1-second history starts 2021-12-09.
- **Data source split.** 23 tickers come from `D:\massive-seconds`. The rest are the same Massive 1-second aggregates via REST on the box. At minute boundaries the 1-second prices match the minute flat-file closes exactly (checked on 3,000 samples per target).
