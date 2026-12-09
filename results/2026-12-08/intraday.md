# Intraday-only deep dive (v3): regular-hours news, retimed to first release, 1s to 60m

Scope: TTWO, LLY and ASML, 2021-12-09 to 2026-12-07. **No overnight or gap analysis.** Builds on study v2 (same
universes, betas, Benzinga/EDGAR news build).
Code: `src/v3_retime.py`, `src/v3_events.py`, `src/v3_study.py`.
Data files: `intraday_v3_stats.csv`, `intraday_v3_predrift.csv`, `intraday_v3_tradability.csv`, `intraday_v3_events.csv.gz`.

## Design
- **Universe of stories.**
  - Benzinga stories relevant to the target (title mention, or 3 or fewer tagged tickers).
  - Plus target EDGAR filings that no Benzinga story matched.
  - Machine-written items (auto filler, options flow, short interest) are dropped.
- **Retiming to first release** (`v3_retime.py`). Candidates in [Benzinga time - 6 h, Benzinga time + 60 s]:
  - **SEC EDGAR** `acceptanceDateTime` (to the second). Same CIK and same ET date. Match if: an earnings story and an 8-K with item 2.02 or an ASML quarterly 6-K; or title similarity >= 0.30 with the EX-99 headline; or the story names the form.
  - **Company wires** (to the minute):
    - LLY: PR Newswire organisation archive, 2021-12 onward.
    - ASML: GlobeNewswire company releases, from Massive's news feed.
    - TTWO: Business Wire releases from take2games.com/ir. **These only go back to 2023-06.**
  - **Godel press-release items** (Oct–Dec 2026).
  - Wire matches need token-Jaccard >= 0.30 (or >= 0.20 with 3 or more shared words).
  - A minute-precision wire time only moves the clock if it is at least 60 s before Benzinga.
  - **Classes:**
    - `retimed`: first release 0–30 min before Benzinga.
    - `followup`: release more than 30 min earlier. The story is commentary on news that was already public, so its effective time is set to the release.
    - `benzinga_time`: no earlier public release found.
  - Both the Benzinga time and the first-release time are kept (`bz_ms`, `eff_ms`).
- **Intraday filter on effective time.**
  - Main window: 09:35:00 <= t < 15:55:00 ET (half days close 13:00).
  - The first and last 5 minutes are flagged `edge` and reported separately below.
  - Several headlines sharing one effective time collapse to one event.
  - Freshness rule: no same-type event in the prior 60 min (30 min for `all_news`).
- **News type** (one label, priority order): earnings/guidance > M&A > FDA/regulatory (approvals, drug pricing) > legal (incl. patents) > China/export > analyst rating > product (launches, sales/reception, GTA buzz, clinical data) > other.
- **Tone:** v2 headline lexicon (+1/0/-1).
- **Prices.**
  - Last regular-session 1-second close before t, i.e. the last trade, forward-filled.
  - 23 tickers were sampled on the PC from `D:\massive-seconds`. ETFs and the remaining universe members came from Massive 1-second REST on the box.
  - Minute-bar fallback where no 1-second trade existed. **99.73% of price points came from 1-second bars.** The fallback was never needed; 0.27% are missing (windows starting at or before the open, or ending after the close).
- **Abnormal return.**
  - `AR = r_target - beta_d * r_bench` over [t, t+h], for h = 1s, 5s, 10s, 30s, 1m, 5m, 15m, 30m, 60m, plus pre-event windows [-5m, 0] and [-1m, 0].
  - Benchmarks: the country index ETF (SPY / SPY / QQQ) and the equal-weight 10-stock correlated universe (v2).
  - Betas: prior-20-day 5-minute OLS.
- **Matched no-news baseline.** For each event, 5 pseudo-events at the **same time of day** on other sessions within +-20 sessions. No target story, filing or wire item may fall within +-60 min. That gives 7,700 pseudo-events.
  - Size test: paired `|AR_event| - mean |AR_pseudo|`.
  - Direction test: mean AR.
  - Tone test: tone x AR.
  - All t-stats are day-clustered.
- **BH-FDR.** Three families (direction, size, tone-signed). Each pools 3 stocks x 2 benchmarks x (types + type x tone splits) x 9 post horizons, main window, n >= 15, giving **918 tests per family**.

## Retiming

| | Benzinga stories | retimed (<= 30 min) | median lag (IQR) | source | follow-ups (> 30 min) |
|---|---|---|---|---|---|
| TTWO | 708 | 46 (6.5%) | 647 s (165–1,454 s) | EDGAR 41, Business Wire 5 | 29 (4.1%), median 69 min |
| LLY | 2,128 | 168 (7.9%) | **214 s (143–335 s)** | PR Newswire 159, Godel PR 5, EDGAR 4 | 98 (4.6%), median 177 min |
| ASML | 554 | 15 (2.7%) | 711 s (406–1,147 s) | EDGAR 10, GlobeNewswire 5 | 37 (6.7%), median 158 min |

- **Most retimable news is not intraday.** Company releases come pre-market or after the close, so retimed stories mostly move *outside* regular hours: TTWO 45 of 46, LLY 134 of 168, ASML 14 of 15.
- Stories whose Benzinga time was intraday but whose first release was outside hours (dropped from the intraday set): TTWO 2, LLY 52, ASML 13.
- **Fresh intraday events (all_news, main window):**
  - TTWO: 262, all at Benzinga time.
  - LLY: 948, of which 31 retimed, 24 EDGAR-only and 3 follow-ups.
  - ASML: 204, of which 3 EDGAR-only and 1 follow-up.
- The rest have no public earlier source. These are mostly analyst ratings, where the broker note itself is not public, and Benzinga-originated items.

## Did retiming remove the pre-story drift?

Universe benchmark, all_news, main window. "Ratio" is mean |AR| divided by the matched no-news baseline.

| | n | pre-5m ratio @Benzinga | pre-5m ratio @first release | pre-1m @Bz | pre-1m @first | post-1m @Bz | post-1m @first |
|---|---|---|---|---|---|---|---|
| **LLY retimed** | 31 | **1.54** | **0.91** | **1.81** | **1.09** | 1.54 | **2.21** |
| LLY, Benzinga time (no earlier source) | 889 | 1.13 | — | 1.11 | — | 1.12 | — |
| TTWO, Benzinga time | 262 | **1.77** | — | 1.50 | — | 1.60 | — |
| ASML, Benzinga time | 200 | **1.72** | — | 1.43 | — | 1.33 | — |

**For the stories that could be retimed (LLY, mostly PR Newswire), retiming removes the pre-story excess.**
- The pre-5m ratio falls from 1.54 to 0.91, and the pre-1m ratio from 1.81 to 1.09.
- The post-1m response gets sharper: 2.21x at the first-release clock vs 1.54x at the Benzinga clock.
- Benzinga's typical lag behind the wire for these stories is about 3.5 minutes.

**For TTWO and ASML, almost no intraday story can be retimed.** The pre-story excess stays as large as the post-story excess (1.7–1.8x over 5 min). The intraday moves start before Benzinga writes. The likely first sources are non-public (broker notes to clients, trade press, social media). TTWO and ASML intraday "news effects" measured on the Benzinga clock are therefore **not** clean reactions.

## Size (absolute move vs matched no-news baseline), universe benchmark, main window

Ratios are shown with BH q in parentheses. Bold means q < 0.05. The full grid, including the ETF benchmark and tone splits, is in `intraday_v3_stats.csv`.

| | n | 1s | 5s | 10s | 30s | 1m | 5m | 15m | 30m | 60m | pre-5m |
|---|---|---|---|---|---|---|---|---|---|---|---|
| TTWO all news | 262 | **1.97 (.032)** | **1.60 (.012)** | **1.74 (.007)** | **1.51 (.003)** | **1.60 (<.001)** | **1.67 (<.001)** | **1.69 (<.001)** | **1.62 (<.001)** | **1.40 (.017)** | 1.77 |
| TTWO analyst rating | 114 | 1.30 | 1.34 | 1.73 (.079) | **1.48 (.019)** | **1.73 (.005)** | **1.52 (.031)** | **1.68 (.002)** | **1.53 (.007)** | 1.33 (.097) | 1.70 |
| TTWO earnings/guidance | 31 | 1.83 | 2.33 | 2.01 | 1.66 | 1.86 (.070) | **2.17 (.013)** | **1.76 (.049)** | 1.83 | 1.74 | 2.71 |
| TTWO product | 72 | 1.49 | 1.09 | 1.11 | 1.26 | 1.13 | 1.46 | 1.80 | 2.01 (.079) | 1.54 | 1.23 |
| LLY all news | 948 | 1.15 | **1.34 (<.001)** | **1.24 (.001)** | **1.25 (.001)** | **1.17 (.008)** | **1.15 (.014)** | **1.14 (.013)** | **1.16 (.008)** | **1.17 (.002)** | 1.14 |
| LLY FDA/regulatory | 168 | 1.92 (.070) | **1.49 (.021)** | 1.24 | **1.36 (.032)** | **1.34 (.025)** | 1.23 | 1.11 | 1.14 | 1.24 (.079) | 1.24 |
| LLY earnings/guidance | 85 | 1.06 | 1.44 | 1.41 | 1.08 | 1.09 | 1.27 | 1.19 | 1.40 (.066) | 1.20 | 1.10 |
| LLY analyst rating | 227 | 0.85 | 1.25 | 1.24 | 1.16 | 1.05 | 1.00 | 1.16 (.093) | 1.12 | 1.14 | 1.01 |
| LLY other | 317 | 1.47 | **1.36 (.018)** | 1.19 | 1.21 | 1.23 | **1.21 (.032)** | **1.20 (.047)** | 1.20 | **1.23 (.032)** | 1.20 |
| LLY M&A / legal / product | 42 / 29 / 111 | | | | | | | | | | none with q < 0.05 |
| ASML all news | 204 | 1.26 | 1.20 | 1.34 | 1.19 | 1.40 | 1.72 (.072) | 1.34 | 1.19 | 1.37 | 1.69 |
| ASML earnings/guidance | 35 | 1.66 | 1.55 | 2.41 | 1.47 | 2.14 | 3.55 | 2.52 | 2.11 | 2.70 | 2.83 |
| ASML analyst / China-export / other | 50 / 26 / 82 | | | | | | | | | | only "other" 5m 1.54 (q .032) |

There is too little data for any test on: FDA (TTWO), M&A (TTWO n=12, ASML n=4), legal (ASML n=5), product (ASML n=8) and China/export (LLY n=8).

## Direction and tone
- **No direction or tone-signed cell survives BH** in any of the 918-test families. The lowest q is 0.58 for direction and 0.37 for tone.
- **Strongest nominal cells** (treat as hypotheses):
  - TTWO **positive-tone analyst ratings** (upgrades / raised targets): **+12.3 bps vs SPY and +11.3 bps vs universe at 5 min** (n=58 on 46 days, hit rate 69%, t 3.3, p 0.002, q 0.58). Tone-signed across all TTWO ratings: +10.9 bps at 5m and +21.2 bps at 15m (n=63, p 0.005–0.009).
  - ASML analyst ratings: +2.9 bps vs QQQ at 1m (n=50, p 0.011). Tone-signed +5.4 bps at 1m (n=25, p 0.004).
  - LLY legal stories: tone-signed -8.4 bps at 5m (n=11, p 0.001). Neutral-tone legal: -26 bps at 60m (n=16, p 0.006).
  - LLY negative-tone product/clinical: -14.6 bps at 60m vs universe (n=49, p 0.010).
  - LLY positive-tone stories overall: +6.4 bps at 15m (n=211, p 0.010).
  - ASML "other": -7.0 bps vs QQQ at 5m (n=82, p 0.004).
  - FDA/regulatory (LLY): mean +2 to +3.5 bps at 15–60m. Not significant.
- **Speed.** Where size effects exist, the excess is present from the **first 1–5 seconds** after the effective time (TTWO 1.6–2.0x at 1–5s; LLY 1.34x at 5s; LLY FDA 1.49x at 5s). The ratio stays roughly flat to 60m. There is no average directional drift after the first minute.

## Edge windows (first/last 5 minutes; flagged, not in the FDR families)
- TTWO: n = 7–9. |AR| is 2.0–6.9x baseline and the move is +37 to +105 bps at 5–30m. p 0.01–0.08, but a handful of days dominate.
- LLY: n=25–28, with no size excess (0.9–1.3x).
- ASML: n = 6–8.

## Tradability (enter N s after the effective time in the tone direction, exit at 5/15/60 min)
- **Costs.** Rough round-trip spread: TTWO 2 bps, LLY 3 bps, ASML 5 bps (+0.5 bps for the ETF hedge leg). A stress case doubles them.
- **Price assumption.** Fills at the last-trade price. There are no quotes, so no queue position or impact is modelled.
- **Result:** among 330 tests, **no positive net cell survives BH**. The 19 cells with q < 0.10 are all **losses**:
  - ASML all_news, 5-min exit: -8 to -12 bps net (n=68, hit rate 25–34%).
  - LLY product, 15-min exit: -7 to -8 bps net (n=59).
- **Best nominal cells** (ETF-hedged):
  - **TTWO analyst ratings**, enter at +10s, exit 15m: gross +22.5 bps, **net +20.0 bps** (stress +17.5), n=63, hit rate 62%, t 2.6, q 0.16. Entering at +1s gives +18.8 net; at +60s, +16.7 net. Exiting at 5m: +8.5 to +9.8 net.
  - TTWO all news (toned): +7.7 to +8.7 bps net at 15m (n=103, q 0.39–0.41).
  - LLY FDA: +4.7 to +4.9 net at 15m (n=85, q 0.43). LLY analyst ratings: +3.5 to +3.8 net at 15m (q 0.43–0.48). Both are about zero after stress costs.
- **Entering on the Benzinga clock** for retimed stories could not be tested: only 8 toned retimed intraday events.
- The TTWO analyst-rating edge shrinks little between +1s and +60s entry. That fits a drift after the headline rather than a seconds-race, but the pre-story drift for TTWO (+5.6 bps over the prior 5 min) says much of the information arrives earlier.

## Caveats
- **Retiming coverage is partial.**
  - No public first-release source exists for analyst notes or for Benzinga-originated items.
  - TTWO's IR feed only goes back to 2023-06.
  - Wire times are minute-precision. A minute-stamped release can be up to 59 s later than the stamp, so the "pre" window may contain some of the release.
- **Benzinga single-name intraday coverage is thin:** 262 (TTWO) and 204 (ASML) fresh events in 5 years. Most cells have n of 30–230.
- **Matched baseline.** Same time of day within +-20 sessions, and no target story or wire item within +-60 min. Market-wide or peer news on pseudo days is not controlled beyond the beta adjustment.
- **Classifier and tone** are rule-based. Only 40–45% of events get a tone.
- **Universe look-ahead** (5-year peer selection) and current-member survivorship, as in v2.
- **Prices.** Last-trade 1-second bars with forward fill. A 1s/5s "move" can be a single print or bid-ask bounce. There are no quotes, so the spread costs are assumptions.
- **No overnight or gap analysis** here, by request. See `summary.md` for v2's overnight results.
