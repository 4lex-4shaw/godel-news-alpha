# Index and universe decision (proposal, awaiting Alex)

Snapshots taken 2026-12-07 (local only, in `data/reference/`, git-ignored):
* S&P 500: 503 lines (Wikipedia), includes TTWO and LLY
* Nasdaq-100: 101 symbols (Nasdaq API), includes TTWO and ASML
* AEX: 25 members (Wikipedia), includes ASML (weight 11.4%)

| Target | Default index benchmark | Universe drawn from | Alternatives |
|---|---|---|---|
| TTWO | S&P 500 (SPY) | S&P 500 members | Nasdaq-100 / QQQ |
| LLY | S&P 500 (SPY) | S&P 500 members | XLV (healthcare) |
| ASML (US ADR) | Nasdaq-100 (QQQ) | Nasdaq-100 members | AEX home-market view: EWN plus US-listed AEX names; true AEX constituent 1m data needs a European vendor |

Note: TTWO is in both S&P 500 and Nasdaq-100. Every list is a **current** snapshot. For a
point-in-time universe, S&P 500 changes are available from Wikipedia's change log, and the NDX/AEX
histories need paid sources (e.g. Norgate) or scraped monthly snapshots. Open question for Alex: for
ASML, should the universe be US-listed peers (Nasdaq-100) or AEX peers?
