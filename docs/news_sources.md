# News sources for the 5-year study (probed 2026-12-08)

Need: Dec 2021 -> now, English + Chinese + home language (Dutch for ASML), precise publish timestamp, headline, ticker tag.
**V** = verified by a real pull on 2026-12-08 (raw files in `data/raw/<source>/`, gitignored). **D** = documented only, not tested (needs a key / paid / blocked).

## Bottom line

No single source gives all three languages with exact timestamps over 5 years. A workable stack:

| Rank | Source | Role | Cost | Status |
|---|---|---|---|---|
| 1 | **SEC EDGAR** (8-K / 6-K, acceptance time to the second) | Primary-source event clock for earnings, M&A, guidance, exec changes (8-K item codes give the category) | free | V, pulled for all 33 tickers |
| 2 | **Massive `/v2/reference/news`** (already paid) | English headlines 2021-12 -> now, 33 tickers, with publisher + tickers + (some) sentiment | in plan | V, pulled in full. Thin for TTWO (~1-5 stories/month in 2025-26), mixed quality (Motley Fool/Zacks commentary, only ~15% Benzinga) |
| 3 | **Benzinga News add-on on Massive** | Full Benzinga newsdesk (headline-only items, analyst/PT changes, FDA, earnings), history to 2009, UTC to the second | **$99/mo individual** (D; our key returns 403 on `/benzinga/v2/news`, V) | Needs Alex's OK + purchase |
| 4 | **PR Newswire org archive** (scrape) | Company press releases to the minute (ET). Lilly = 469 releases since 2021-12 | free | V for LLY only. TTWO is on Business Wire (connection refused), ASML on GlobeNewswire (403) |
| 5 | **GDELT DOC 2.0 API** | Multilingual breadth; Dutch for ASML works; `seendate` is crawl time, not publish time; body-match so noisy; very heavily rate-limited from this box | free | V (samples) |
| 6 | **EODHD news** | Yahoo-Finance-heavy aggregator, seconds precision, history to >=2021-12 (V on demo tickers AMZN/AAPL only) | paid plan, price not verified (D) | Needs sign-up |
| 7 | **Eastmoney search / AKShare `stock_news_em`** | Chinese; only the last ~4-6 months, capped ~1000 hits/keyword | free | V, sample only; cannot give 5 years |
| - | Premium: RavenPack, Dow Jones/Factiva, LSEG MRN, Bloomberg | The real answer for multilingual machine-readable history | $25k-$35k+/yr | D |

**Not viable:** Alpaca news (Benzinga archive was removed in Nov 2026; new Fiscal.ai feed starts 2026-04-29), Tiingo news ($30/mo, only 3 months queryable), Finnhub free (1 year), Marketaux free (3 articles/call, no stated depth).

## Verified numbers

### Massive `/v2/reference/news` (V, full pull, `data/raw/massive_news/<TICKER>.jsonl`)
Key `MASSIVE_API_KEY` in `/home/box/secrets/massive.env` (never committed). Endpoint `https://api.massive.com/v2/reference/news` (api.polygon.io also still works). Cursor-paginated (`next_url`), 1000/page, `published_utc.gte/.lt` window filters. Archive starts at least 2018-11 (LLY first hit); we pulled from 2021-12-01.

| Ticker | First story | 2021(Dec) | 2022 | 2023 | 2024 | 2025 | 2026 (to Dec 8) | Total |
|---|---|---|---|---|---|---|---|---|
| TTWO | 2021-12-01 | 18 | 386 | 243 | 104 | 24 | 57 | 832 |
| ASML | 2021-12-01 | 29 | 333 | 398 | 492 | 215 | 338 | 1,805 |
| LLY | 2021-12-01 | 61 | 577 | 844 | 850 | 457 | 783 | 3,572 |

Peers pulled too (counts by year are in the file lines; total 132,307 rows / 87,550 unique ids across 33 tickers; an article tagged with several tickers appears once per queried ticker). Examples: AMZN 22,323, MSFT 18,488, AMD 7,604, NFLX 6,474, RDDT 358, XYZ 204, INCY 271.

* **Publishers (target tickers):** Motley Fool, Zacks, Benzinga (186 TTWO / 127 ASML / 475 LLY), MarketWatch (stops ~2024), Seeking Alpha (stops ~2024), Investing.com, GlobeNewswire (LLY from 2024, ASML from 2022). Zacks vanished in 2025 for all three. **TTWO is nearly empty in 2025-26.**
* **Timestamp precision:** ISO UTC, 20 chars (`...Z`) always. Share with `:00` seconds (i.e. minute or coarser): TTWO 58%, ASML 65%, LLY 67% overall. By publisher: MarketWatch 100%, GlobeNewswire 98%, Investing.com 95%, Motley Fool 79%, Zacks 65%, Seeking Alpha 29%, **Benzinga 4%** (real seconds). Time is the aggregator's publish time, which can be later than the wire.
* **Language:** English only (a few percent of titles contain non-ASCII symbols; no Chinese/Dutch stories).
* **Tags:** ~52-57% of stories list <=3 tickers; 36-45% mention the company in the title, so a relevance filter is needed. `insights` (sentiment/reasoning) present on 89 / 769 / 1,508 stories for TTWO/ASML/LLY.
* **Benzinga add-on / partner endpoints on this plan: NOT included.** `/benzinga/v1|v2/news`, `analyst-insights`, `earnings`, `ratings`, `guidance`, `bulls-bears-say`, `/tmx/v1/corporate-events`, `/stocks/financials/v1/income-statements` all return 403 "not entitled". Entitled extras: `/vX/reference/tickers/{t}/events`, `/stocks/filings/vX/risk-factors`, `/stocks/v1/short-interest`, `/v3/reference/tickers`.
* Massive's own KB (D): Benzinga News add-on = $99/mo individual (20% off annual), history from 2009-04-27, `published` to the second, but it is *Benzinga's* publish time (press releases arrive as Benzinga items, no original wire time).

### SEC EDGAR (V, `data/raw/edgar/<TICKER>_filings.jsonl`, `src/edgar_fetch.py`)
Free, no key, needs a User-Agent with contact. `acceptanceDateTime` is UTC to the second (93-98% of rows have non-zero seconds). Forms kept: 8-K(/A), 6-K, 10-K, 10-Q, 20-F, 425, SC 13D/G, DEF 14A/DEFA14A, S-3ASR, 424B2/5.

| Ticker | Filings since 2021-12 | 8-K or 6-K by year (2022 / 23 / 24 / 25 / 26) | Notes |
|---|---|---|---|
| TTWO | 127 | 19 / 12 / 12 / 9 / 7 | 8-K item codes, e.g. 2.02 earnings, 7.01 Reg FD |
| LLY | 95 | 10 / 7 / 12 / 9 / 7 (+2 in Dec 2021) | many items are 8.01 |
| ASML | 45 | 14 / 6 / 7 / 5 / 7 | foreign private issuer: 6-K only, sparse. ASML's own IR press release list (needed for Dutch-timed releases) returned **403** to scripted fetch (investor.asml.com) - needs a browser |

Headlines: the index gives form + item codes + primary doc URL, not a headline; the EX-99.1 title would need one extra fetch per filing (not done).

### PR Newswire organisation archive (V for LLY, `data/raw/prnewswire/eli-lilly-and-company.jsonl`)
469 Lilly releases from 2021-12-01 to 2026-12-07 (2021: 10, 2022: 78, 2023: 93, 2024: 76, 2025: 102, 2026: 110), publish time to the **minute** in ET (stored as UTC too), real headlines. Public HTML pages, paged ~25/page back to 2017. Scraper polite (2.5 s/page). Check PRN terms before redistributing. Take-Two (Business Wire: connection refused from the box) and ASML (GlobeNewswire: 403) not reachable the same way.

### GDELT DOC 2.0 (V, `data/raw/gdelt/*.jsonl`, `src/gdelt_fetch.py`)
`https://api.gdeltproject.org/api/v2/doc/doc?mode=artlist&startdatetime=...&enddatetime=...`. **Date windows work for history** (verified 2021-11 .. 2026-03 despite the "3 months" in older docs). Max 250 per query. The server throttles to 1 request / 5 s and returned 429 for many queries, so a 5-year sweep from this box is slow (~5 min per successful query). Raw GKG 15-min files on `data.gdeltproject.org` returned HTTP 200 over https (checked 2022-03-15 14:00 file: 7 MB zip, 1,685 rows) - that is the path for a full bulk sweep, not done.

| Query (1-month window) | Hits (cap 250) | Languages |
|---|---|---|
| "Take-Two Interactive" 2021-11 / 2022-03 / 2023-03 / 2024-03 / 2026-03 | 250 / 136 / 65 / 107 / 63 | 90-100% English (rest FR/RU/DE) |
| ASML 2021-11 / 2022-03 / 2023-03 / 2024-03 / 2025-03 | 250 each (capped) | EN 53-77%, Dutch 16-47% (Dutch rises over time: deaandeelhouder.nl, iex.nl, beurs.nl, belegger.nl) |
| `ASML sourcelang:dutch` 2024-03 | 208 | Dutch |
| "Eli Lilly" 2021-11 .. 2024-03 | 250 each (capped) | 88-100% English |
| `礼来` / `阿斯麦` `sourcelang:chinese`, 2024-03 | **0** | 0 hits in the one window tested; Chinese coverage of these names looks thin (not swept across years) |

* **Timestamp:** `seendate` = first time GDELT crawled the URL, UTC, always on a 15-minute boundary (100% of 3,079 sampled rows), not the publisher time. Good enough for ordering, not for minute-level event study.
* **Precision of matches is poor:** the query matches page body, only 7-37% of returned titles mention the company (e.g. an ASML query returns a Connecticut economy story). Needs entity/title filtering.

### Eastmoney (V, `data/raw/eastmoney/<TICKER>.jsonl`, `src/eastmoney_search_fetch.py`)
Same backend as AKShare `stock_news_em`. `search-api-web.eastmoney.com/search/jsonp`, 100/page, at most ~10 pages (~1000 hits) per keyword, sorted by time. Timestamps are naive China time to the second.

| Ticker (keyword) | Stories | Date range |
|---|---|---|
| LLY (礼来) | 1,000 | 2026-08-19 -> 2026-12-08 |
| ASML (阿斯麦 + ASML) | 1,421 (1,340 unique) | 2026-06-09 -> 2026-12-08 |
| TTWO (Take-Two) | 72 | 2026-06-17 -> 2026-12-04 |

`ak.stock_news_em` itself returns only ~10 newest rows. So Chinese history **before mid-2026 is not available from Eastmoney**; no free Chinese source with 5-year depth was found.

### EODHD (V with the public `demo` key, AMZN/AAPL only; `data/raw/eodhd_demo/AMZN.US.jsonl`)
`GET https://eodhd.com/api/news?s=AMZN.US&from=&to=&limit=1000` returned 856 stories for 2021-12, 684 for 2023-06, 1,000 (capped) for 2025-06; ~95% finance.yahoo.com syndication. Timestamps ISO with seconds (~39% are `:00`). `demo` key is refused for LLY (403), so TTWO/ASML/LLY depth is **unverified** - needs a paid key (price not verified). Each request costs 5 API calls. English only in practice.

## Documented only (not verified)

| Source | Depth | Cost | Notes |
|---|---|---|---|
| Alpaca news `/v1beta1/news` | **Now only from 2026-04-29** | free key | Docs still say "since 2015", but Alpaca's head of market data confirmed (forum, 2026-11-24) Benzinga was dropped for licensing reasons and the whole Benzinga archive removed; replacement is Fiscal.ai. Endpoint returns 401 without keys (V). Not worth signing up |
| Tiingo news | 3 months queryable (D, pricing page); up to 15 yr only via sales | $30/mo individual | not useful |
| Finnhub `company-news` | Free: 1 year, North America only; Fundamental-1 ($50/mo/market): 3 years; Fundamental-2: 20 years (price not confirmed) | free..$50+ | needs sign-up; returns 401 without key (V) |
| Marketaux | no archive depth published; free = 100 req/day x 3 articles | free / $29-$199/mo | snippets only; 30+ languages claimed; 401 without key (V) |
| NewsAPI.ai / Event Registry | archive since 2014, full text, 50+ languages incl. Chinese/Dutch | $90/mo (5K tokens; archive search = 5 tokens per searched year per query); 2,000 free tokens cover only last 30 days | best-priced multilingual archive; not tested (free tier covers only the last 30 days) |
| Benzinga direct | since 2009 | no public price (licensing@benzinga.com) | |
| RavenPack (Bigdata.com), Dow Jones DNA/Factiva, LSEG MRN | 2000s+, multilingual, entity-tagged, ms timestamps | quote only; roughly $25k+/yr for LSEG per vendor-comparison sites | not self-serve |
| Bloomberg Terminal | 2000s+ | ~$32k/yr single seat (reported); B-PIPE/Data License separate | |
| Cailian Press, Sina Finance, AKShare other funcs | recent only | free | not tested beyond Eastmoney |
| ANP / FD (Dutch) | paywalled archives | subscription | not tested; Dutch free alternative = GDELT Dutch domains above |
| ASML IR / GlobeNewswire / Business Wire | back to 2000s | free | scripted fetch blocked (403 / refused); would need a browser |

## Recommendation

1. **Now, free:** build the event clock from EDGAR (8-K/6-K) + Massive news (English) + PR Newswire (LLY) and keep the Godel feed for Oct 2026 onward (Godel also has zh/nl stories there).
2. **If Alex approves $99:** one month of the Massive **Benzinga News** add-on gives second-precision Benzinga newsdesk history since 2009 for all 33 tickers. It stacks on the existing Stocks Starter key (valid to ~2027-01-07); pull everything in a day, then cancel.
3. **For Chinese/Dutch history:** NewsAPI.ai ($90/mo, archive since 2014) is the cheapest self-serve option that claims both; GDELT Dutch domains are the free fallback for ASML. Chinese-language pre-2026 coverage for these three US/EU names is likely thin everywhere - treat the Chinese leg as 2026-only (Eastmoney + Godel) unless a premium feed is bought.
4. Everything about timing: use the earliest timestamp across sources per story cluster (EDGAR/PRN wire time beats aggregator time).

## Reproduce
```
python3 src/massive_news_fetch.py [TICKER...]   # resumable by month; state in data/state/massive_news_done.json
python3 src/edgar_fetch.py [TICKER...]
python3 src/prnewswire_fetch.py eli-lilly-and-company
python3 src/gdelt_fetch.py                       # resumable (data/state/gdelt_done.json)
.venv-news/bin/python src/eastmoney_search_fetch.py
```
Raw files are append-only with `_pulled_at`; dedupe downstream by `id`/`url` (re-running a pull appends a fresh batch).

## Massive "Benzinga News" add-on (`/benzinga/v2/news`), probed 2026-12-08

Bought by Alex on 2026-12-08 (Individual, monthly). It renews 2027-01-08, and the plan is to cancel it on 2027-01-03. All downloads below are already finished.

**Entitlement check:**

| Endpoint | Result |
|---|---|
| `GET /benzinga/v2/news` | **200** |
| `/benzinga/v1/news` | 404 (no such path) |
| `/benzinga/v1/{ratings, earnings, guidance, bulls-bears-say, analyst-insights, consensus-ratings/TTWO, firms, analysts}` | 403 "not entitled" (these are separate Benzinga add-ons) |

**API:**
- Filters: `tickers` (also `.any_of` / `.all_of`), `published.gte/.lt`, `channels`, `tags`, `author`, and `stocks`. Use `sort=published.asc`.
- `limit` can go up to 50000. Paging is by cursor through `next_url`, and `apiKey` must be re-appended to it.
- Rate-limit header: `x-ratelimit-limit: 50000`. We were never throttled at 4–5 requests per second. A full month (about 25k stories) arrives in about 1–4 s using `limit=10000` pages.

**Fields:**
- `benzinga_id`, `title`, `teaser`, `body` (HTML), `tickers`, `channels`, `tags`, `author`, `url`, `images`, `published`, `last_updated`.
- 89.5% of study-ticker stories have a non-empty body. Some items are headline-only.
- Titles contain HTML entities (`&#39;`).

**Depth:**
- The earliest story is `2009-04-27T18:39:00Z`, matching the documented start.
- Volume: about 5k stories/month in 2010, 10–13k/month in 2011–19, and 18–28k/month from 2022 on.

**Timestamp precision:**
- `published` is UTC to **the second**. 98.1% of study-ticker stories have a non-:00 seconds field (94.7% in 2009 and about 98.5% from 2012 on).
- So this is real second-level time, unlike `/v2/reference/news`.
- `last_updated` differs from `published` on 50% of stories (later edits). **Use `published` as the event time.**

**Study tickers** (`src/benzinga_news_downloader.py tickers`, giving `data/raw/benzinga_news/<T>.jsonl` with state in `data/state/benzinga_news_tickers.json`). The pull runs through 2026-12-07 inclusive. Columns: all-history rows / rows published since 2021-12-09 (the study window).

| T | all | since 2021-12-09 | T | all | since 2021-12-09 | T | all | since 2021-12-09 |
|---|---|---|---|---|---|---|---|---|
| TTWO | 2,592 | 1,076 | ASML | 1,970 | 1,327 | LLY | 6,377 | 3,410 |
| APP | 1,593 | 1,241 | RDDT | 997 | 997 | UBER | 5,766 | 3,634 |
| NFLX | 14,214 | 5,309 | XYZ | 583 | 583 | DASH | 2,004 | 1,564 |
| GOOG | 26,001 | 12,492 | AMZN | 31,681 | 15,811 | MSFT | 26,455 | 15,297 |
| META | 12,425 | 12,416 | MRK | 6,387 | 2,378 | JNJ | 7,430 | 2,611 |
| ABBV | 4,047 | 1,841 | PFE | 10,488 | 3,604 | AMGN | 4,081 | 1,345 |
| BMY | 4,580 | 1,637 | GILD | 5,182 | 1,400 | VTRS | 448 | 373 |
| VRTX | 2,608 | 1,035 | INCY | 1,728 | 653 | LRCX | 2,332 | 1,393 |
| AMAT | 3,469 | 1,791 | KLAC | 1,696 | 905 | TER | 1,303 | 656 |
| MU | 8,421 | 4,707 | MRVL | 3,919 | 2,289 | AMD | 11,318 | 7,037 |
| INTC | 11,846 | 5,463 | AVGO | 5,598 | 3,822 | MCHP | 1,656 | 823 |

- **All 33 tickers:** 231,195 rows (178,467 unique stories, since one story can tag several study tickers).
- **Tickers are tagged by their symbol at publication time.** Old symbols were pulled as aliases: `FB.jsonl` (13,872, META before 2022-06), `SQ.jsonl` (3,728, XYZ before 2025-01) and `MYL.jsonl` (1,948, VTRS predecessor).
- A handful of `benzinga_id`s appear twice within a ticker (for example, re-issued items). Dedupe on `benzinga_id`, keeping the latest `last_updated`.

**Full archive (all tickers):**
- Location: `D:\massive-benzinga\` on the desktop, written by Scheduled Task `MassiveBenzingaDownloader` (at logon plus hourly, resumable, single-instance lock). Setup script: `src/massive_benzinga_setup_windows.ps1`.
- Layout: `<YYYY>/<YYYY-MM>.jsonl.gz`, plus `manifest.csv`, `logs/progress.json` (refreshed every 60 s) and `COMPLETE.txt`.
- The current month is stored as `2026-12.upto-2026-12-08.jsonl.gz`.
- Result: **2,950,133 stories in 213 month files, 1.65 GB gzip**, covering 2009-04-27 → 2026-12-07. Finished 2026-12-08 at 14:55 ET after about 7.5 min.
- A second copy was pulled on the box at `data/raw/benzinga_archive/` (gitignored).
- To extend later: rerun with a later `--cutoff`. Finished months are never rewritten. For December 2026, a new `upto-` file would overlap the old one, so dedupe on `benzinga_id`.
